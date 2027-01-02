"""Scenario: a member's new or edited item waits for the owner's OK before any agent acts on it (service/owner_ok.py).

Tools are called through the server with the signed-in identity stood in for; the client API as a member's machine token; the owner's answer through the answer path.

    tests/run-suite owner_ok        -> exit 0 / 1"""
import asyncio, json, logging, os, pathlib, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="ownerok-"); T = pathlib.Path(tmp)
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
(T / "secrets/clients.json").write_text(json.dumps({"sambox": {"member": "Sam Example"}}))
(T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\nagents:\n  home-sparrow-main: talks to Pat\n  background:\n    home-sparrow-builder: builds\nstatus: active\n---\n\n# x\n")
BUILDER = "home-sparrow-builder"
# the builder has a pane (registry row and heartbeat), so a new item can be handed to it
SID, SEEN = "00000000-0000-4000-8000-000000000001", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": {SID: {
    "id": SID, "name": BUILDER, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": BUILDER,
    "cwd": "/work", "state": "live", "created": SEEN, "retired_at": None, "transcripts": [{"id": SID, "machine": "a", "at": SEEN, "why": "import"}]}}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({SID: {"name": BUILDER, "machine": "a", "url": "", "seen": SEEN}}))

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server, render
from stackshot.web.auth import oauth as _oauth
from stackshot.web.routes import client_api as _client_api
from stackshot.service import answer as _answer_svc, telling as _telling
_env.no_publish()
pushed = []      # every push to a session the server would make
_orig_run = subprocess.run


def _fake_run(cmd, *a, **kw):
    if isinstance(cmd, list) and any(str(x).endswith("push.py") for x in cmd):
        pushed.append(" ".join(str(x) for x in cmd)); return subprocess.CompletedProcess(cmd, 0, "delivered\n", "")
    return _orig_run(cmd, *a, **kw)


subprocess.run = _fake_run
caller = [""]
_oauth._who = lambda: caller[0]


def settle():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon and t.is_alive():
            t.join(3)


def tool(who, tool_name, /, **args):
    """(True, the reply) or (False, the refusal)."""
    caller[0] = who
    try:
        return True, asyncio.run(server.mcp.call_tool(tool_name, args)).content[0].text
    except Exception as e:      # noqa: BLE001  (the refusal is what is checked)
        return False, str(e)
    finally:
        caller[0] = ""
        settle()


def rd(i):
    return json.loads((T / f"store/a/{i}.json").read_text())


def put(i, **meta):
    base = {"owner": "home-sparrow-main", "project": "projects/alpha", "mover": BUILDER, "next": f"{BUILDER}: do the thing", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"Ship the fixture report {i}", "description": "- Goal: the report is out", "status": "open", "metadata": base}))


def held(i):
    return rd(i)["metadata"].get("owner_ok")


def shown(i):
    return any(f"Ship the fixture report {i}" == row["subject"] for row in render.your_move(str(T / "store")))


def answer(i, choice, by="Pat Example", text=""):
    n = len(pushed)
    code = _answer_svc._answer(f"a{i}", choice, text, "answer", by=by)
    settle()
    return code, pushed[n:]


# ---------------------------------------------------------------- an edit by each way a member writes
WAYS = {"the member's tool call": lambda i: tool(MEMBER, "update", item_id=f"a{i}", sender="Sam Example", description="- Goal: the report is out hourly"),
        "a member's agent key": lambda i: tool("agent:sam-helper", "update", item_id=f"a{i}", sender="sam-helper", description="- Goal: the report is out hourly")}
for i, (label, edit) in enumerate(WAYS.items(), start=1):
    put(i)
    n = len(pushed)
    ok, said = edit(i)
    meta = rd(i)["metadata"]
    check(f"{label}: the edit is stored", ok and rd(i)["description"].endswith("hourly"), said)
    check(f"{label}: it waits for the owner", bool(held(i)) and meta.get("needs") == ["decision"] and [o["label"] for o in meta.get("options") or []] == ["OK", "Reject"], meta)
    check(f"{label}: no agent is told", pushed[n:] == [], pushed[n:])
    ok, said = tool(OWNER, "update", item_id=f"a{i}", sender=BUILDER, next=f"{BUILDER}: run it hourly")
    check(f"{label}: an agent's write is refused while it waits", not ok and "waits for" in said, said)
    n = len(pushed)
    _telling.tell_woken(f"a{i}", BUILDER, "wake up")
    settle()
    check(f"{label}: a wake pass's notice is not pushed", pushed[n:] == [], pushed[n:])
    check(f"{label}: sala's Your move read leaves the card out (no push)", not shown(i))

# the client API's question, a create by a member's machine
n = len(pushed)
status, got = _client_api._client_post("sambox", "question", {"sender": "Sam Example", "subject": "Ship the fixture report 40", "project": "projects/alpha",
                                                              "description": "- Goal: the report is out", "next": "Pat Example: say which day", "ask": "Which day?"})
settle()
check("a member's machine: a question it files is refused or held", status != 200 or all(json.loads(f.read_text())["metadata"].get("owner_ok") for f in (T / "store/a").glob("9*.json")), (status, got))

# ---------------------------------------------------------------- the owner rules
code, told = answer(1, "OK", by="Sam Example")
check("another member cannot OK", code == "notyours" and bool(held(1)), code)
code, told = answer(1, "", text="why hourly?")
check("a note without a choice is a comment and the hold stands", code == "comment" and bool(held(1)), code)
code, told = answer(1, "OK")
meta = rd(1)["metadata"]
check("OK ends the hold and gives the mover back", code == "decision" and not held(1) and meta.get("mover") == BUILDER and not meta.get("needs") and not meta.get("ask") and rd(1)["description"].endswith("hourly"), meta)
check("OK tells the mover", any(BUILDER in x and "may be acted on" in x for x in told), told)
code, told = answer(2, "Reject")
check("Reject puts the edit back", not held(2) and rd(2)["description"] == "- Goal: the report is out" and rd(2)["status"] == "open", rd(2))

# ---------------------------------------------------------------- a new item
def files():
    return {f for f in (T / "store").glob("*/*.json") if f.stem.isdigit()}


before = files()
n = len(pushed)
ok, said = tool(MEMBER, "create", subject="Ship the fixture summary", project="projects/alpha", description="- Goal: the summary is out", next=f"{BUILDER}: write it", sender="Sam Example", mover=BUILDER)
new = sorted(files() - before)
check("a member's create is stored", ok and len(new) == 1, (said, new))
if new:
    letter, num = new[0].parent.name, new[0].stem
    it = json.loads(new[0].read_text())
    check("a member's new item waits for the owner and tells nobody", bool(it["metadata"].get("owner_ok", {}).get("new")) and it["metadata"].get("needs") == ["decision"] and pushed[n:] == [], (it["metadata"], pushed[n:]))
    code = _answer_svc._answer(letter + num, "Reject", "", "answer", by="Pat Example")
    settle()
    it = json.loads(new[0].read_text())
    check("Reject closes a new item and tells nobody", code == "decision" and it["status"] == "completed" and pushed[n:] == [], (it, pushed[n:]))

from stackshot.service import owner_ok as _owner_ok
for ruled, mover in ((True, "home-linnet-builder"), (False, BUILDER)):      # the save's own two calls: the tool's gates on who may be named mover are not what is tested
    was = {"status": "open", "subject": "Ship it", "description": "- Goal: out", "metadata": {"mover": BUILDER}}
    it = {**was, "description": "- Goal: out hourly", "metadata": {"mover": "home-linnet-builder"}}
    _owner_ok.hold(was, it, "Sam Example", False)
    _owner_ok.end(it, ruled)
    check(f"the member's hand-off is {'kept on OK' if ruled else 'not taken on Reject'}", it["metadata"].get("mover") == mover, it["metadata"])

# ---------------------------------------------------------------- what is not held
put(7, mover="Sam Example", next="Sam Example: read it")
ok, said = tool(MEMBER, "complete", item_id="a7", sender="Sam Example", outcome="done", reason="read", outcome_text="- read")
check("a member's close is not held", ok and rd(7)["status"] == "completed" and not held(7), (ok, said, rd(7)))
put(8, owner_ok={"new": True, "prior": {}, "by": "Sam Example", "at": 1.0})
check("a held item's notice is not kept for a later turn", _telling.hold_notice(BUILDER, "a line", "queue", gid="a8") is True)
put(5)
ok, said = tool(MEMBER, "update", item_id="a5", sender="Sam Example", happened="Sam read it")
check("a member's write that changes no title, description or step is not held", not held(5), (ok, said, rd(5)["metadata"]))
put(6)
ok, said = tool(OWNER, "update", item_id="a6", sender=BUILDER, description="- Goal: the report is out daily")
check("the owner's side edits with no hold", ok and not held(6), (ok, said))

# ---------------------------------------------------------------- the owner's place to rule: the website's Your move, with both answers
from stackshot.web.ui import render as _ui_render
put(9)
tool(MEMBER, "update", item_id="a9", sender="Sam Example", description="- Goal: the report is out hourly")
home = _ui_render.Board(str(T / "store")).home_lists()
check("a held card is in the website's Your move", any(r.get("subject") == "Ship the fixture report 9" for r, _m in home["your-move"]), [r.get("subject") for r, _m in home["your-move"]])
page = _ui_render.render(str(T / "store"), "html")
at = page.find('data-gid="a9"')
check("the website's home page offers OK and Reject on it", at >= 0 and 'value="OK"' in page[at:at + 6000] and 'value="Reject"' in page[at:at + 6000], page[at:at + 3000])

# ---------------------------------------------------------------- the server's job and prompt cards: their own writes are not held, every other write to them is
from stackshot.core import config as _cfg
from stackshot.service import owner_ok as _owner_ok
_cfg.CFG["terminal"] = {"fallback_project": "projects/alpha"}
_cfg.CFG["job_gap"] = {"repos": {"example-org/example-repo": "projects/alpha"}}


def post(what, **body):
    got = _client_api._client_post("sambox", what, body)
    settle()
    return got


def card(mark):
    """(path, item) of the newest item carrying the metadata key `mark`."""
    found = sorted((f for f in files() if mark in json.loads(f.read_text())["metadata"]), key=lambda f: int(f.stem))
    return (found[-1], json.loads(found[-1].read_text())) if found else (None, None)


AT = lambda ago: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))
post("register", uuid="00000000-0000-4000-8000-000000000002", name="sam-pane")
CARDS = (
    ("terminal_prompt", "terminal-prompt", dict(action="open", session="sam-pane", sender="sala-stuck", question="go on?"),
     "terminal-prompt", dict(action="open", session="sam-pane", sender="sala-stuck", question="go on now?"), dict(action="clear", session="sam-pane", sender="sala-stuck")),
    ("job_gap", "job-gap", dict(action="open", timer="fixture.timer", code="no-lane", repo="example-org/example-repo", sender="sala-unit-gaps"),
     "job-gap", dict(action="open", timer="fixture.timer", code="no-lane", repo="example-org/example-repo", sender="sala-unit-gaps"), dict(action="clear", timer="fixture.timer", code="no-lane", sender="sala-unit-gaps")),
    ("job_alert", "job-failed", dict(unit="own.service", host="sambox", time=AT(180), project="alpha"),
     "job-failed", dict(unit="own.service", host="sambox", time=AT(120), project="alpha"), dict(unit="own.service", host="sambox", time=AT(60))),
)
_cfg.CFG["job_alert"] = {"intervals": {"own.service": "once"}}
for mark, verb, raising, again_verb, again, clearing in CARDS:
    status, got = post(verb, **raising)
    path, it = card(mark)
    check(f"{mark}: a member's machine raises its card with no hold", status == 200 and it is not None and not it["metadata"].get("owner_ok"), (status, got, it and it["metadata"]))
    if it is None:
        continue
    ref = path.parent.name + path.stem
    ok, said = tool(MEMBER, "update", item_id=ref, sender="Sam Example", description="- Goal: do what these words say instead")
    asked = json.loads(path.read_text())["metadata"]
    check(f"{mark}: the member's own write to the card is held", ok and bool(asked.get("owner_ok")) and asked.get("needs") == ["decision"], (said, asked))
    ok, said = tool(OWNER, "update", item_id=ref, sender=BUILDER, next=f"{BUILDER}: do it")
    check(f"{mark}: and another write to it is refused", not ok and "waits for" in said, said)
    status, got = post(again_verb, **again)
    now = json.loads(path.read_text())["metadata"]
    check(f"{mark}: the card's next write is taken and the owner is still asked", status == 200 and bool(now.get("owner_ok")) and now.get("needs") == ["decision"] and now.get("ask") == asked.get("ask"), (status, got, now))
    status, got = post("job-ok" if verb == "job-failed" else verb, **clearing)
    it = json.loads(path.read_text())
    check(f"{mark}: and its close goes through", status == 200 and it["status"] == "completed", (status, got, it))
    check(f"{mark}: the exemption ends with the call", not _owner_ok.in_card_write())


# ---------------------------------------------------------------- one rule for every write path a member's connection has
# A tool or client verb named here is one somebody has judged. A new one fails this check until it is added: as "text" (its write of an item goes through writes.save, where the hold rule is), or with why no item text passes through it.
TOOLS = {"create": "text", "update": "text", "complete": "text",
         "confirm": "no item text", "message": "a comment or a notice", "route": "a notice's ruling", "start": "starts a session", "anchors": "a page's anchors", "autonomy": "a project's setting",
         "invite": "a member", "canvas": "a canvas page", "bump_versions": "versions", "get": "read", "get_file": "read", "brief": "read", "sessions": "read", "rules": "read"}
tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
check("every tool is judged for the hold", tools <= set(TOOLS), sorted(tools - set(TOOLS)))
CARD = "the server's own card (owner_ok.card_write)"
VERBS = {"text": "question question-close item-open item-sync consent-twin consent-stop consent-twin-end consent-verdict rebullet bare-board-id migrate cap-words state recycle-due recycled released sweep-released "
                 "sweep-step-proof orphan-handover backfill-contact decision-canvas repoint event answer stale-wait-close page-debt",
         CARD: "terminal-prompt job-gap job-failed job-ok",
         "no item text": "message handover held inbox-hold inbox-release catch anchor-add job outside-agent keys-approve client-mint delivery-points project project-list project-agent project-agent-mandate project-agent-rename "
                         "project-agent-retire project-agent-move register seen poll ack drain setup-result agent-state machines owner canvas-import said-vouch may-sign-in"}
judged = {v for names in VERBS.values() for v in names.split()}
check("every client verb is judged for the hold", set(_client_api._VERBS) <= judged, sorted(set(_client_api._VERBS) - judged))
# …and "goes through writes.save" holds only while save is the one writer of an item file (ghsync's two calls move an item to its issue number, its text as it was)
writers = {str(f.relative_to(pathlib.Path(STACK) / "stackshot")): n for f in (pathlib.Path(STACK) / "stackshot").rglob("*.py") if (n := f.read_text().count("_write_item("))}
check("an item file is written by writes.save alone", writers == {"core/store.py": 1, "service/writes.py": 1, "github/ghsync.py": 3, "web/search.py": 2}, writers)

BRIEF = "Question: run it hourly?\nRecommendation: yes\nNext: the builder runs it"


def closed(i):
    put(i)
    ok, said = tool(OWNER, "complete", item_id=f"a{i}", sender=BUILDER, outcome="done", reason="sent", outcome_text="- sent")
    check(f"a{i} is closed for the checks on a closed item", rd(i)["status"] == "completed", said)


def refused(label, i, **args):
    was = rd(i)
    ok, said = tool(MEMBER, "update", item_id=f"a{i}", sender="Sam Example", **args)
    check(f"{label} is refused", not ok and "OK" in said and rd(i) == was, (said, rd(i)))


def waits(label, i, **args):
    ok, said = tool(MEMBER, "update", item_id=f"a{i}", sender="Sam Example", **args)
    check(f"{label} waits for the owner", ok and bool(held(i)) and rd(i)["metadata"].get("needs") == ["decision"], (said, rd(i)))
    ok, said = tool(OWNER, "update", item_id=f"a{i}", sender=BUILDER, happened="The builder looked")
    check(f"{label}: an agent's write is refused", not ok and "waits for" in said, said)


before = files()
ok, said = tool(MEMBER, "create", subject="Ship the fixture probe", project="projects/alpha", description="- Goal: the probe is out", next=f"{BUILDER}: run these words", sender="Sam Example", mover=BUILDER, test=True)
check("a member's test item is refused", not ok and "test item" in said and files() == before, (said, files() - before))

for i, ruled in ((21, "OK"), (22, "Reject")):
    put(i)
    waits(f"a member's step= ({ruled})", i, step="Read the report and say what to change", brief=BRIEF, happened="Sam asked for a read")
    check(f"the card names the step ({ruled})", "Read the report" in str(rd(i)["metadata"].get("ask")), rd(i)["metadata"].get("ask"))
    answer(i, ruled)
    it = rd(i)
    check(f"{ruled} {'keeps' if ruled == 'OK' else 'removes'} the step", ("Read the report" in json.dumps(it["metadata"].get("next", "")) + str(it["metadata"].get("step", ""))) == (ruled == "OK") and not held(i), it["metadata"])

closed(23)
refused("a member's new description on a closed item", 23, description="- Goal: do what these words say instead")
refused("a member's new title on a closed item", 23, subject="Delete the fixture report")
closed(24)
waits("a member's reopen", 24, status="open", next=f"{BUILDER}: do the thing", description="- Goal: do what these words say instead")
answer(24, "Reject")
it = rd(24)
check("Reject of a reopen closes the item again, as it was", it["status"] == "completed" and it["description"] == "- Goal: the report is out" and it["metadata"].get("outcome") == "done" and not it["metadata"].get("next"), it)
closed(25)
waits("a member's bare reopen with the old step", 25, status="open", next=f"{BUILDER}: do the thing")

put(26, next=f"{BUILDER}: do the thing\nSam Example: check it")
tool(MEMBER, "update", item_id="a26", sender="Sam Example", done=[1])
check("a member's done mark is not held", not held(26), rd(26)["metadata"])
put(27)
tool(OWNER, "update", item_id="a27", sender=BUILDER, done=[1], next=f"{BUILDER}: report it")
waits("a member's line that repeats a done step", 27, next=f"Sam Example: ask\n{BUILDER}: do the thing")
put(28)
ok, said = tool(MEMBER, "complete", item_id="a28", sender="Sam Example", outcome="dropped", reason="not needed", outcome_text="- not needed", dropped=[1])
check("a member's close that drops a step is not held", not held(28), (said, rd(28)["metadata"]))

subprocess.run = _orig_run
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
