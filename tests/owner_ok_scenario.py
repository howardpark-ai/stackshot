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
    ok, said = tool(BUILDER and OWNER, "update", item_id=f"a{i}", sender=BUILDER, next=f"{BUILDER}: run it hourly")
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
check("a member's machine: no write of an item goes unheld", status != 200 or all(json.loads(f.read_text())["metadata"].get("owner_ok") for f in (T / "store/a").glob("9*.json")), (status, got))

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

subprocess.run = _orig_run
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
