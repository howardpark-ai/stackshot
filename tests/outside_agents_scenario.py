"""Scenario test for a tool call that names an outside agent (service/outside_agents.py, web/middleware.py `_AgentKeys`): an agent a member brought from outside the instance, whose record is the registry's.

Fixture data in a scratch folder (tests/_create_env.py), the tools called through the server's own middleware, the signed caller and the record set by the test, no network and no database (the record's own
rules are tests/registry_outside_agents_scenario.py). Covers, with `[agent_keys] mode` off, observe and enforce:

  1  the owner      a write sent as their outside agent goes through where an unknown name is refused, and the item and the message-log row name the agent and its member; the next write without one clears both
  2  anyone else    another member, and an agent signed in by its key, do not write under that name, and each refusal is one access-log line that holds no argument
  3  a label        a member who does not run the board writes under the server's label as before, with their outside agent recorded beside it
  4  one writer     a write sent as an outside agent names no other writer
  5  ended          the name of an ended agent is refused, for its owner too
  6  inside first   a name an agent or a session of the instance has is that agent's, whatever the record says
  7  no record      a record or a roster that cannot be read leaves the name as unknown as before
  8  the key        a call that carries an agent key is the key's, never the outside agent's

    tests/run-suite outside_agents  -> exit 0 / 1"""
from _create_env import attempt, check, finish, server
import asyncio, contextlib, io, json, types

from fastmcp import Client
from stackshot.anchors import anchors as _anc
from stackshot.core import access_log as _access
from stackshot.core import config as _cfg
from stackshot.registry import outside_agents as record
from stackshot.registry import reader as _reader
from stackshot.service import agent_keys as ak, messaging as _msg, outside_agents as oa, writes as _writes
from stackshot.web import middleware as _mw
from stackshot.web.auth import oauth as _oauth

OWNER, OTHER, MEMBER = "oliver@example.com", "ada@example.com", "pat@example.com"
_cfg.CFG["members"] = [{"name": "Oliver", "aliases": ["Ollie"], "emails": [OWNER], "admin": True}, {"name": "Ada", "emails": [OTHER], "admin": True}, {"name": "Pat", "emails": [MEMBER]}]
WHO = [OWNER]
_oauth._who = lambda: WHO[0]
_oauth._agent = lambda: WHO[0].removeprefix(_oauth.AGENT_LABEL) if WHO[0].startswith(_oauth.AGENT_LABEL) else ""

ROWS = {n: record.Entry(n, m, p, ended) for n, m, p, ended in (
    ("my-app", "ollie", "chat app", False), ("my-second-app", "Oliver", "chat app", False), ("old-app", "Oliver", "chat app", True),
    ("ada-app", "Ada", "chat app", False), ("pat-app", "Pat", "assistant", False), ("gone-app", "Zoe", "assistant", False), ("home-front", "Oliver", "chat app", False))}
READ = [_reader.Read("database", outside=ROWS)]
def _read():
    if isinstance(READ[0], Exception): raise READ[0]
    return READ[0]
_reader.read = _read
HOMES = {"home-front": "main", "team-back": "main"}
WORLD = ak.World(board="main", board_of=HOMES.get, is_person=lambda w: w.strip().casefold() in ("oliver", "ada", "pat"))
ak.load_world = lambda: WORLD
LINES: list[dict] = []
_real_event = _access.event
def _event(name, outcome="ok", **kw):
    LINES.append({"event": name, "outcome": outcome, **kw})
    return True
_access.event = _event

HEADERS: dict[str, str] = {}
_mw.get_http_headers = lambda include=None: HEADERS
SEEN: list[dict] = []
def drive(who, tool, **args):
    """(the refusal or "", what the tool got: its arguments, the outside agent of the call, and the stamps an item and a message-log row of it carry) of one call through the middleware alone."""
    WHO[0] = who
    SEEN.clear()
    async def nxt(ctx):
        item = {"written_by_outside": "left-over", "written_by_for": "left-over"}
        _writes.record_writer(item, str(ctx.message.arguments.get("sender") or "x"), None)
        SEEN.append({"args": ctx.message.arguments, "via": oa.via(), "item": item, "row": _msg._id_fields()})
        return "r"
    ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=tool, arguments=args))
    with contextlib.redirect_stderr(io.StringIO()):
        out, why = attempt(lambda: asyncio.run(_mw._AgentKeys().on_call_tool(ctx, nxt)))
    return why, (SEEN[0] if SEEN else None)
def refusals(): return [(r["detail"]["claimed"], r.get("reason"), r.get("tool")) for r in LINES if r["event"] == oa.REFUSED_EVENT]
def stamps(seen): return {k: seen["item"].get(k) for k in ("written_by", "written_by_outside", "written_by_for")}

def set_mode(m): _cfg.CFG["agent_keys"] = {"mode": m, **({"no_key_log_from": "2020-01-01"} if m == ak.ENFORCE else {})}

for mode in (ak.OFF, ak.OBSERVE, ak.ENFORCE):
    set_mode(mode)
    # 1  the owner
    LINES.clear()
    why, seen = drive(OWNER, "update", sender="My-App", item_id="1")
    check(f"{mode}: the owner's write as their outside agent runs, under its name", why == "" and seen["args"]["sender"] == "my-app" and not LINES, (why, seen, LINES))
    check(f"{mode}: the item names the agent and its member as they are called now", stamps(seen) == {"written_by": "my-app", "written_by_outside": "my-app", "written_by_for": "Oliver"}, seen["item"])
    check(f"{mode}: the message-log row names both", (seen["row"].get("outside"), seen["row"].get("for")) == ("my-app", "Oliver"), seen["row"])
    check(f"{mode}: nothing of it is left after the call", oa.via() is None and "outside" not in _msg._id_fields())
    why, seen = drive(OWNER, "update", sender="my-second-app", item_id="1")
    check(f"{mode}: two agents of one product are told apart by name", why == "" and seen["via"].name == "my-second-app")
    why, seen = drive(OWNER, "update", sender="team-back", item_id="1") if mode != ak.ENFORCE else drive(OWNER, "update", item_id="1")
    check(f"{mode}: a write that names none carries none, and clears what the item had", why == "" and seen["via"] is None and stamps(seen)["written_by_outside"] is None and stamps(seen)["written_by_for"] is None, (why, seen))
    why, seen = drive(OWNER, "update", sender="no-such-app", item_id="1")
    check(f"{mode}: an unregistered name is judged as before", (why != "") == (mode == ak.ENFORCE) and (seen is None or seen["via"] is None), why)
    LINES.clear()
    why, seen = drive(OWNER, "get", sender="ada-app", item_id="1")
    check(f"{mode}: a read claims nothing", why == "" and seen["via"] is None and not refusals())

    # 2  anyone else
    for who, tool, args in ((OTHER, "update", {"sender": "my-app", "item_id": "PRIVATE-TEXT"}), (OTHER, "message", {"sender": "MY-APP", "to": "team-back", "text": "PRIVATE-TEXT"}),
                            (OWNER, "create", {"sender": "ada-app"}), (OWNER, "update", {"work": {"text": "t", "state": "doing", "agent": "ada-app"}}), (OWNER, "create", {"owner": "ada-app"})):
        LINES.clear()
        why, seen = drive(who, tool, **args)
        check(f"{mode}: {who} does not {tool} as another member's outside agent", "not an outside agent of yours" in why and seen is None and [(r["actor"], r["reason"], r["tool"]) for r in LINES if r["event"] == oa.REFUSED_EVENT] == [({OWNER: "Oliver", OTHER: "Ada"}[who], oa.NOT_YOURS, tool)], (why, LINES))
        check(f"{mode}: the line of it holds no argument, and the text not whose it is", "PRIVATE-TEXT" not in json.dumps(LINES) and not any(n in why for n in ("Ada", "Oliver")), (why, LINES))
    LINES.clear()
    why, _ = drive(OWNER, "update", sender="gone-app")
    check(f"{mode}: the agent of someone who is no member here is nobody's", "not an outside agent of yours" in why, why)
    why, seen = drive("", "update", sender="my-app")
    check(f"{mode}: with no signed-in person the record proves nothing", seen is None or seen["via"] is None, (why, seen))
    if mode != ak.OFF:
        why, seen = drive(_oauth.AGENT_LABEL + "team-back", "update", sender="my-app")
        check(f"{mode}: an agent signed in by its key does not write under it", why != "" and seen is None, (why, seen))

    # 3  a label
    LINES.clear()
    why, seen = drive(MEMBER, "update", sender="pat-app", item_id="1")
    check(f"{mode}: a member who does not run the board keeps the server's label", why == "" and seen["args"]["sender"] == "non-owner board-member Pat", (why, seen))
    check(f"{mode}: with their outside agent beside it", stamps(seen) == {"written_by": "non-owner board-member Pat", "written_by_outside": "pat-app", "written_by_for": "Pat"}, seen["item"])
    why, seen = drive(MEMBER, "update", sender="my-app", item_id="1")
    check(f"{mode}: another member's agent in a name the label replaces is no claim", why == "" and seen["via"] is None and seen["args"]["sender"] == "non-owner board-member Pat" and not refusals(), (why, seen))

    # 4  one writer
    LINES.clear()
    why, seen = drive(OWNER, "create", sender="my-app", owner="team-back")
    check(f"{mode}: a write sent as an outside agent names no other writer", "One write has one writer" in why and seen is None and refusals() == [("my-app", oa.SENDER_DIFFERS, "create")], (why, LINES))
    why, seen = drive(OWNER, "update", sender="my-app", work={"text": "reading", "state": "doing", "agent": "my-app"})
    check(f"{mode}: and may name itself twice", why == "" and seen["via"].name == "my-app", why)
    why, seen = drive(OWNER, "update", sender="my-app", mover="team-back", next="team-back: look at it")
    check(f"{mode}: whom a write is for stays free", why == "" and seen["args"]["mover"] == "team-back", why)

    # 5  ended
    LINES.clear()
    why, seen = drive(OWNER, "update", sender="old-app")
    check(f"{mode}: an ended agent's name is refused", "was ended" in why and seen is None and refusals() == [("old-app", oa.ENDED, "update")], (why, LINES))

    # 5b  an invisible character does not make a registered name another one
    for ch in ("\u200b", "\x00", "\u200f", "\ufeff"):
        for name, want in ((f"ada-app{ch}", "not an outside agent of yours"), (f"{ch}old-app", "was ended")):
            why, seen = drive(OWNER, "update", sender=name)
            check(f"{mode}: {name!a} is judged as the name it is stored as", want in why and seen is None, (why, seen))
    why, seen = drive(OWNER, "update", sender="my-app\u200b", owner="my-app")
    check(f"{mode}: and the owner's own is theirs", why == "" and seen["args"]["sender"] == "my-app" and seen["via"].name == "my-app", (why, seen))

    # 5c  no sender, and the agent in another argument that names the writer
    why, seen = drive(OWNER, "create", owner="my-app")
    check(f"{mode}: with no sender the agent another writer argument names is the writer", why == "" and seen["args"]["sender"] == "my-app" and seen["via"].name == "my-app", (why, seen))

    # 6  inside first
    LINES.clear()
    why, seen = drive(OTHER, "update", sender="home-front")
    check(f"{mode}: a name an agent of the board has is judged as that agent's", why == "" or "outside agent" not in why, why)
    why, seen = drive(OWNER, "update", sender="home-front")
    check(f"{mode}: and is never an outside agent", (seen is None or seen["via"] is None) and not refusals(), (why, seen))

    # 7  no record
    for what, got in (("a database that is down", _reader.Read("down")), ("a registry with no such table", _reader.Read("database")), ("no registry database", None), ("a reader that raises", RuntimeError("boom"))):
        READ[0] = got
        LINES.clear()
        why, seen = drive(OWNER, "update", sender="my-app")
        check(f"{mode}: {what} leaves the name unregistered", (why != "") == (mode == ak.ENFORCE) and (seen is None or seen["via"] is None) and not refusals(), (why, seen))
    READ[0] = _reader.Read("database", outside=ROWS)

# a member whose name is their address is shown by the part before the @, and one who runs only a board of their own keeps the label there
set_mode(ak.ENFORCE)
_cfg.CFG["members"].append({"name": "kim@example.com", "emails": ["kim@example.com"]})
ROWS["kim-app"] = record.Entry("kim-app", "kim@example.com", "assistant", False)
why, seen = drive("kim@example.com", "update", sender="kim-app")
check("an address is not stamped whole", why == "" and seen["item"]["written_by_for"] == "kim", (why, seen))
real_restricted = _mw._scope.restricted
_mw._scope.restricted = lambda who: True
why, seen = drive(OWNER, "update", sender="my-app")
check("a board's admin who does not run the instance writes under the label, the agent beside it", why == "" and seen["args"]["sender"].startswith("non-owner board-member") and seen["via"].name == "my-app", (why, seen))
_mw._scope.restricted = real_restricted

# a name the instance has: a session the registry or the heartbeat lists, in any case and however many share it, and a label of the config
check("an unused name is free", not oa._inside("free-app"))
real_spellings, real_index = oa._sr.spellings, oa._sr._sessions_index
oa._sr.spellings = lambda n: ["Ops-Runner"] if n == "ops-runner" else []
check("a session's name in other capitals, or one several sessions share, is taken", oa._inside("ops-runner"))
oa._sr.spellings = real_spellings
oa._sr._sessions_index = lambda: {"u": {"name": "Heart-Beat"}, "v": {"name": None}}
check("so is one only the heartbeat lists", oa._inside("heart-beat"))
oa._sr._sessions_index = real_index
_cfg.CFG.setdefault("front", {})["turn_senders"] = ["Night-Report"]
check("and a label the config gives a right to", oa._inside("night-report"))
del _cfg.CFG["front"]["turn_senders"]
check("and an agent's name with a number, which the relay reads as the agent", oa._inside("home-front-2") and not oa._inside("free-app-2"))
check("and a word the checklist reads as no one", oa._inside("done") and oa._inside("todo"))
check("and a member's, one who joined later included", oa._inside("pat"))
_cfg.CFG["members"][1]["agents"] = ["ada-helper"]
check("and a session the config lists as a member's", oa._inside("ada-helper"))
del _cfg.CFG["members"][1]["agents"]
for name in ("ada-app (chat)", "".join(chr(ord(c) + 0xFEE0) if c != "-" else c for c in "ada-app")):
    why, seen = drive(OWNER, "update", sender=name)
    check(f"{name!a} is judged as the name it reads as", "not an outside agent of yours" in why, (why, seen))

# 8  the key
real_verify = ak.verify
for mode in (ak.OBSERVE, ak.ENFORCE):
    set_mode(mode)
    for what, proven in (("a key of an agent of the board", "team-back"), ("a key that could not be checked", ak.UNCHECKED)):
        ak.verify = lambda tool, args, headers, p=proven: p
        ak.vm_held = lambda agent: False
        why, seen = drive(OWNER, "update", sender="my-app")
        check(f"{mode}: {what} makes the call no outside agent's", seen is None or seen["via"] is None, (why, seen))
ak.verify = real_verify

# a write of the tools themselves, through the whole server
set_mode(ak.ENFORCE)
def call(who, tool, **args):
    WHO[0] = who
    async def go():
        async with Client(server.mcp) as c:
            return (await c.call_tool(tool, args)).content[0].text
    return attempt(lambda: asyncio.run(go()))
made, why = call(OWNER, "create", subject="[home] read the plan", description="- Goal: the plan is read\n- Done when read", project="projects/alpha", sender="my-app", mover="team-back", next="team-back: read the plan\nmy-app: check what was read")
check("an outside agent files an item, with a step for itself in it", made.startswith("created ") and not why, (made, why))
stored = [i for i in _anc.items() if i.get("written_by_outside") == "my-app"]
check("the stored item says who wrote it and for whom", len(stored) == 1 and stored[0]["written_by_for"] == "Oliver" and stored[0]["written_by"] == "my-app", stored)
_, why = call(OTHER, "create", subject="[home] read the plan again", description="- Goal: the plan is read\n- Done when read", project="projects/alpha", sender="my-app", mover="team-back", next="team-back: read it")
check("another member files none as it", "not an outside agent of yours" in why, why)
_access.event = _real_event

finish("outside agents scenario")
