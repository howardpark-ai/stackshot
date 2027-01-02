"""Scenario test for the shadow check of the board-boundary write rule (service/agent_keys.py, service/tool_access.py, web/middleware.py `_AgentKeys`) — fixture roster, no live store, no network, no server socket.

A write is judged against the sender the call claims: off does nothing, observe writes one `agent_key_shadow` access-log line for a write the rule would refuse and lets the call go on, enforce refuses
it with the rule named. Covers:

  1  classes     every tool the tools folder registers is in the read/write table, and the table names no tool that is not registered; canvas and anchors are judged by their arguments; an unlisted tool is a write
  2  decide      a read is never judged; a write by an agent of the board, by a person, by a user agent of another board, passes; a write by an unknown sender or by an agent of another board is judged, with the rule
  3  no_sender   a call with no sender (missing, empty, no string) claims nothing and is never judged, in every mode
  4  off         nothing is written and nothing is refused, and a mode that is no word of the three reads as off (a config note says so)
  5  observe     one line for each would-refuse call with tool, board, sender and rule, in the access-log file; none for a call the rule lets through; the call goes on; no argument or text reaches the line
  6  enforce     the call is refused with a text that names the rule, and the refusal writes no access-log line; a call the rule lets through is not refused
  7  fault       a roster that cannot be built lets the call through in every mode
  8  middleware  `_AgentKeys` is the one place: the tool runs after an observed call and not after an enforced refusal; it is added to the server

  9  header      the agent key header of a call (stage three): off reads nothing; observe/enforce verify the key, keep the agent in `VERIFIED` for the call and reset it after, and write one `agent_key_mismatch`
                 line for a write whose key proves nobody (`key-unknown`) or another agent than its sender (`sender-differs`); no line for a match, a read or a call with no key; nothing is ever refused for a
                 key, no key text reaches the line, a fault of the check lets the call through

 11  notes       a `message` by an agent of another board is how a note reaches this board: never refused, by `check` or the middleware, and logged as `observed`; its `create`, `update`,
                 `complete` and `route` are judged as before, and so is a `message` by a sender the roster lists nowhere

  10  stamp      stage four: a write made with a key the store knows records the verified agent as `written_by_verified` on the item (`writes.record_writer`) and as `verified` on the message-log row (`messaging._id_fields`);
                 a write with no key clears the item's field and adds none to the row; mode off records nothing

  12  key rules  `no_key_log_from` and `wrong_key_log_from`: a write with no key, or with another agent's, goes through and is logged for three full days after the day named, then is refused; the
                 personal board's user agent, a member, a cross-board message, a signed-in agent and a call with no sender are not held to them; unset or `off`, as before
  13  session ids  a sender that is a transcript id of the key's agent, or the cse_ id a report ties to one, is that agent; another agent's or an unmapped id is refused and logged by id; an unquoted TOML date switches a rule on

    tests/run-suite agent_keys_shadow         -> exit 0 / 1"""
import asyncio, dataclasses, datetime as dt, io, json, os, pathlib, re, sys, tomllib, types, contextlib, zoneinfo

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="agentkeysshadow-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, rulebook=False, rules=False, sessions="sala")
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_AUTH"): os.environ.pop(k, None)
from fastmcp.exceptions import ToolError
from stackshot.core import config as _cfg, config_notes as _notes, access_log as _access
from stackshot.service import agent_keys as ak
from stackshot.tools import rulebook_scan as _scan
from stackshot.web import middleware as _mw
from stackshot.service import tool_access as _acc
from stackshot.service import agent_key_store as _ks

ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

def set_mode(m):
    if m is None: _cfg.CFG.pop("agent_keys", None)
    else: _cfg.CFG["agent_keys"] = {"mode": m}

HOMES = {"home-front": "main", "team-back": "main", "old-name": "main", "other-bot": "second", "user-agent": "mine"}
WORLD = ak.World(board="main", board_of=HOMES.get, is_person=lambda w: w.strip().casefold() == "oliver", user_agents=frozenset({"user-agent"}))
def call(tool, **a): return tool, a

def lines():
    out = []
    for f in sorted((T / "state/access").glob("*.jsonl")) if (T / "state/access").exists() else []:
        out += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in out if r["event"] == ak.EVENT]

def run_check(tool, args, world=WORLD):
    """check() with the journal line kept off the suite's output: (the ToolError text or "", the journal text)"""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try: ak.check(tool, args, world=lambda: world)
        except ToolError as e: return str(e), err.getvalue()
    return "", err.getvalue()

# ---- 1 classes
registered = set(_scan.server_tools(pathlib.Path(STACK) / "stackshot/web/server.py"))
check("every registered tool is in the read/write table", registered <= set(_acc.TOOL_CLASS), sorted(registered - set(_acc.TOOL_CLASS)))
check("the table names no tool that is not registered", set(_acc.TOOL_CLASS) <= registered, sorted(set(_acc.TOOL_CLASS) - registered))
check("every class is read, write or by-args", set(_acc.TOOL_CLASS.values()) <= {_acc.READ, _acc.WRITE, _acc.BY_ARGS})
check("a by-args tool has its test", {t for t, c in _acc.TOOL_CLASS.items() if c == _acc.BY_ARGS} == set(_acc._WRITES_BY_ARGS))
check("the five item and message writes are writes", all(_acc.is_write(t, {}) for t in ("create", "update", "complete", "confirm", "message")))
check("get, brief and sessions are reads", not any(_acc.is_write(t, {"sender": "x"}) for t in ("get", "brief", "sessions", "get_file", "rules", "autonomy", "start")))
check("canvas read, history and list are reads; add, update and undo are writes",
      [_acc.is_write("canvas", {"action": a}) for a in ("read", "history", "list", "add", "update", "undo")] == [False, False, False, True, True, True])
check("anchors with add or remove is a write, without is a read", _acc.is_write("anchors", {"add": ["x"]}) and _acc.is_write("anchors", {"remove": ["x"]}) and not _acc.is_write("anchors", {"project": "p"}))
check("a tool the table does not list counts as a write", _acc.is_write("brand-new-tool", {}))

# ---- 2 decide
def rule(tool, **a): return ak.decide(tool, a, WORLD)[0]
check("a write by an agent of the board passes", rule("update", sender="home-front") == "" and rule("message", sender="team-back") == "")
check("a write by an old name of an agent of the board passes", rule("update", sender="old-name") == "")
check("the sender is matched without case", rule("update", sender="Home-Front") == "")
check("a read by a sender of another board passes (every agent reads on every board)", rule("get", sender="other-bot") == "" and rule("brief", sender="nobody") == "")
check("a canvas read by another board's agent passes, its add is judged", rule("canvas", action="read", sender="other-bot") == "" and rule("canvas", action="add", sender="other-bot") == ak.OTHER_BOARD)
check("a write by an agent of another board is other-board", rule("update", sender="other-bot") == ak.OTHER_BOARD)
check("a write by an unknown sender is unknown-sender", rule("update", sender="nobody-here") == ak.UNKNOWN_SENDER)
check("a write by a script label is unknown-sender", rule("message", sender="(a script on a box)") == ak.UNKNOWN_SENDER)
check("a write by a person of the board passes", rule("update", sender="Oliver") == "")
check("a user agent of another board writes on this board", rule("update", sender="user-agent") == "")
check("a call that names another board is judged against that board", ak.decide("update", {"sender": "other-bot", "board": "second"}, WORLD)[0] == "" and ak.decide("update", {"sender": "home-front", "board": "second"}, WORLD) == (ak.OTHER_BOARD, "home-front", "second"))
check("decide returns the sender and the board it judged", ak.decide("update", {"sender": " other-bot ", "item_id": "5"}, WORLD) == (ak.OTHER_BOARD, "other-bot", "main"))

# ---- 3 no sender
for m in (ak.OFF, ak.OBSERVE, ak.ENFORCE):
    set_mode(m)
    before = len(lines())
    outs = [run_check("update", a) for a in ({}, {"sender": ""}, {"sender": "   "}, {"sender": None}, {"sender": 5}, {"sender": ["other-bot"]}, {"item_id": "3"})]
    check(f"{m}: a call with no sender is never judged", all(e == "" for e, _ in outs) and len(lines()) == before, outs)
    check(f"{m}: decide gives no rule for a call with no sender", all(ak.decide("update", a, WORLD)[0] == "" for a in ({}, {"sender": ""}, {"sender": None}, {"sender": 5})))

# ---- 4 off
for m in (None, "off", "OFF", "", "observed", "on", 1, True, ["observe"]):
    set_mode(m)
    before = len(lines())
    e, j = run_check("update", {"sender": "nobody-here", "text": "SECRET-TEXT"})
    check(f"mode {m!r} reads as off: nothing refused, nothing written", ak.mode() == ak.OFF and e == "" and len(lines()) == before and j == "", (ak.mode(), e, j))
_cfg.CFG["agent_keys"] = "observe"
check("a table that is no table reads as off", ak.mode() == ak.OFF)
_cfg.CFG.pop("agent_keys", None)
check("a bad mode is named by a config note", any("[agent_keys] mode" in n for n in _notes.notes({**_cfg.CFG, "agent_keys": {"mode": "observed"}})), None)
check("a good mode, and no key, make no config note",
      not any("[agent_keys]" in n for n in _notes.notes({**_cfg.CFG, "agent_keys": {"mode": "observe"}})) and not any("[agent_keys]" in n for n in _notes.notes({**_cfg.CFG})))
set_mode("OBSERVE")
check("a mode is read without case", ak.mode() == ak.OBSERVE)

# ---- 5 observe
set_mode("observe")
SECRET = "SECRET-TEXT-9f3a"
before = len(lines())
e1, _ = run_check("update", {"sender": "other-bot", "item_id": "12", "text": SECRET, "description": SECRET})
e2, _ = run_check("message", {"sender": "nobody-here", "to": "team-back", "text": SECRET})
e3, _ = run_check("update", {"sender": "home-front", "text": SECRET})
e4, _ = run_check("get", {"sender": "other-bot", "item_id": SECRET})
e5, _ = run_check("update", {"sender": "Oliver", "text": SECRET})
got = lines()[before:]
check("observe refuses nothing", e1 == e2 == e3 == e4 == e5 == "", (e1, e2, e3, e4, e5))
check("observe writes one line for each would-refuse call and none for the others", len(got) == 2, got)
check("the line names tool, board, sender and rule", [(r["tool"], r["board"], r["actor"], r["reason"]) for r in got] == [("update", "main", "other-bot", ak.OTHER_BOARD), ("message", "main", "nobody-here", ak.UNKNOWN_SENDER)], got)
check("the line is a refused outcome of the event", all(r["outcome"] == "refused" and r["changes"] == [] for r in got), got)
raw = "".join(p.read_text(encoding="utf-8") for p in (T / "state/access").glob("*.jsonl"))
check("no argument or text reaches the line", SECRET not in raw and "item_id" not in raw and "team-back" not in raw, raw[-400:])
before = len(lines())
run_check("update", {"sender": "A very long sender label that is no session name at all " * 3, "text": SECRET})
check("a sender that has no name shape is kept as a question mark", lines()[before:][0]["actor"] == "?", lines()[before:])

# ---- 6 enforce
set_mode("enforce")
before = len(lines())
e1, _ = run_check("update", {"sender": "other-bot"})
e2, _ = run_check("update", {"sender": "nobody-here"})
e3, _ = run_check("update", {"sender": "home-front"})
e4, _ = run_check("get", {"sender": "other-bot"})
check("enforce refuses a write by an agent of another board and names the rule", e1.startswith("Refused: other-bot belongs to another board, not main.") and "writes only on its own board" in e1, e1)
check("enforce refuses a write by an unknown sender and names the rule", e2.startswith("Refused: nobody-here is not a registered agent of the main board."), e2)
check("enforce lets an agent of the board and a read through", e3 == "" and e4 == "", (e3, e4))
check("an enforced refusal writes no access-log line of its own", len(lines()) == before)
e5, _ = run_check("update", {"sender": "x y z; DROP"})
check("a sender that has no name shape is not echoed in the refusal", "DROP" not in e5 and e5.startswith("Refused: the sender is not"), e5)

# ---- 7 fault
# the live world of a shared board's own process: the home instance beside the boards folder is no row of its listing and, with no [board_create] main_state, none of its agents is in the roster
HOME = T / "home"
for d in ("conf/boards", "store", "state"): (HOME / d).mkdir(parents=True)
(HOME / "conf/stackshot.toml").write_text(f'[frontdoor]\n[behind_frontdoor]\nboard_name = "home"\n[board]\nkind = "personal"\n[paths]\nstore = "{HOME}/store"\nstate = "{HOME}/state"\n', encoding="utf-8")
(HOME / "store/project-record.json").write_text(json.dumps({"board": {"front": "home-front"}, "projects": {"p1": {"page": "projects/x", "agents": {"home-front": "front", "home-lead": "lead"}}}}), encoding="utf-8")
_cfg.CFG["board_create"] = {"boards_dir": str(HOME / "conf/boards")}
ak._cache = None
live = ak.load_world()
def judged(tool, sender): return ak.decide(tool, {"sender": sender}, live)[0]
for t in ("create", "update", "canvas", "message"):
    got = ak.decide(t, {"sender": "Home-Front", "action": "create"}, live)[0]
    check(f"live world: the home board's user agent may {t} on a board whose roster does not list it", got == "", got)
check("live world: a message of another agent of the home board arrives", judged("message", "home-lead") == ak.CROSS_MESSAGE, judged("message", "home-lead"))
check("live world: its write is still refused, as another board's", judged("update", "home-lead") == ak.OTHER_BOARD, judged("update", "home-lead"))
check("live world: a name no board lists is still unknown, for a message too", judged("message", "stranger") == ak.UNKNOWN_SENDER, judged("message", "stranger"))
# the user agent sending by its session id, on a board whose roster lists it elsewhere and on one that does not list it
for where, board_of in (("lists it", {"home-front": "main"}.get), ("does not list it", lambda _: None)):
    w = ak.World(board="second", board_of=board_of, is_person=lambda _: False, user_agents=frozenset({"home-front"}), names_of_id=lambda i: ["Home-Front"] if i == "session_e1" else [])
    for t in ("update", "message"):
        got = ak.decide(t, {"sender": "session_e1"}, w)[0]
        check(f"the user agent's {t} by session id passes on a board that {where}", got == "", got)
del _cfg.CFG["board_create"]
ak._cache = None

def broken(): raise OSError("roster unreadable")
for m in (ak.OBSERVE, ak.ENFORCE):
    set_mode(m)
    before = len(lines())
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try: ak.check("update", {"sender": "nobody-here"}, world=broken); raised = False
        except Exception: raised = True
    check(f"{m}: a roster that cannot be built lets the call through with one stderr line", not raised and len(lines()) == before and err.getvalue().startswith("agent keys: check not made for update"), err.getvalue())

# ---- 8 middleware
ak._cache = (10 ** 12, WORLD)          # the live loader hands the fixture world (a cache that never ages)
_orig_mono = ak.time.monotonic
ak.time.monotonic = lambda: 10 ** 12 + 1
async def drive(tool, args):
    ran_tool = []
    async def nxt(ctx): ran_tool.append(1); return "result"
    ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=tool, arguments=args))
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try: out = await _mw._AgentKeys().on_call_tool(ctx, nxt)
        except ToolError as e: return "refused", str(e), ran_tool
    return "ok", out, ran_tool
try:
    set_mode("observe"); before = len(lines())
    st, out, ran_tool = asyncio.run(drive("update", {"sender": "other-bot", "item_id": "1"}))
    check("middleware, observe: the tool runs and its reply is returned, one line is written", (st, out, ran_tool) == ("ok", "result", [1]) and len(lines()) == before + 1, (st, out, ran_tool))
    set_mode("enforce"); before = len(lines())
    st, out, ran_tool = asyncio.run(drive("update", {"sender": "other-bot", "item_id": "1"}))
    check("middleware, enforce: the call is refused and the tool does not run", st == "refused" and "another board" in out and ran_tool == [], (st, out, ran_tool))
    st, out, ran_tool = asyncio.run(drive("update", {"sender": "home-front", "item_id": "1"}))
    check("middleware, enforce: an agent of the board's own call goes through", (st, ran_tool) == ("ok", [1]))
    set_mode("off")
    st, out, ran_tool = asyncio.run(drive("update", {"sender": "nobody-here"}))
    check("middleware, off: the call goes through", (st, ran_tool) == ("ok", [1]))
finally:
    ak.time.monotonic = _orig_mono
os.environ["STACKSHOT_AUTH"] = "off"   # the server is only imported to run a call through its middleware: nothing signs in
from stackshot.web import server
def served(args):
    try: asyncio.run(server.mcp.call_tool("update", args))
    except ToolError as e: return str(e)
    return ""
ak._cache = (10 ** 12, WORLD); set_mode("observe"); before = len(lines())
said = served({"sender": "other-bot", "item_id": "1"})
check("the served update runs the check: another board's agent writes one line", len(lines()) == before + 1, (said, before, len(lines())))
said = served({"sender": "other-bot", "item_id": "1", "no_such_argument": "x"})
check("the server runs the check after the argument-shape refusal: a badly shaped call is refused for its shape and writes no line",
      "no_such_argument" in said and len(lines()) == before + 1, (said, before, len(lines())))
set_mode("off")
check("the example config documents the key with mode off", re.search(r'(?m)^# mode = "off"', (pathlib.Path(STACK) / "stackshot.example.toml").read_text(encoding="utf-8")) is not None)
check("the docs name the key and the three modes", all(w in (pathlib.Path(STACK) / "docs/configuration-integrations.md").read_text(encoding="utf-8") for w in ("`[agent_keys] mode`", "`observe`", "`enforce`", "agent_key_shadow")))

# ---- 9 header
def mlines(): return [r for r in lines_of(ak.MISMATCH_EVENT)]
def lines_of(ev):
    out = []
    for f in sorted((T / "state/access").glob("*.jsonl")) if (T / "state/access").exists() else []:
        out += [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [r for r in out if r["event"] == ev]
KEY = _ks.issue("home-front", board="main", machine="box-a", mark=_ks.ORDINARY); KEY_B = _ks.issue("team-back", board="main", machine="box-a", mark=_ks.ORDINARY)
H = ak.HEADER
check("the header name is one lower-case word of hyphens", H == "x-stackshot-agent-key")
for m in (None, "off", "bogus"):
    set_mode(m); before = len(mlines())
    check(f"{m}: verify reads no key and writes no line", ak.verify("update", {"sender": "team-back"}, {H: KEY}) == "" and len(mlines()) == before)
for m in (ak.OBSERVE, ak.ENFORCE):
    set_mode(m); n0 = len(mlines())
    check(f"{m}: a key that proves the sender is verified and writes no line", ak.verify("update", {"sender": "Home-Front"}, {H: KEY}) == "home-front" and len(mlines()) == n0)
    check(f"{m}: a key and no sender is verified and writes no line", ak.verify("update", {}, {H: KEY}) == "home-front" and len(mlines()) == n0)
    check(f"{m}: no key, an empty key or a header of another name writes no line and verifies nobody", all(ak.verify("update", {"sender": "x"}, h) == "" for h in ({}, {H: ""}, {H: "  "}, {"x-other": KEY}, None, {H: 5})) and len(mlines()) == n0)
    check(f"{m}: a read by another sender with a key writes no line", ak.verify("get", {"sender": "team-back"}, {H: KEY}) == "home-front" and len(mlines()) == n0)
    got = ak.verify("update", {"sender": "team-back", "board": "main", "item_id": "9", "subject": "private text"}, {H: KEY})
    ls = mlines()[n0:]
    check(f"{m}: a key of one agent on a write by another logs sender-differs, still verifies the key's agent",
          got == "home-front" and len(ls) == 1 and (ls[0]["outcome"], ls[0]["actor"], ls[0]["reason"], ls[0]["tool"], ls[0]["board"], ls[0]["detail"]) == ("observed", "home-front", ak.SENDER_DIFFERS, "update", "main", {"claimed": "team-back"}), ls)
    check(f"{m}: the line holds no key and no argument text", KEY not in json.dumps(ls) and "private text" not in json.dumps(ls))
    n1 = len(mlines()); bogus = "ssk_" + "q" * 43
    got = ak.verify("message", {"sender": "someone"}, {H: bogus}); ls = mlines()[n1:]
    check(f"{m}: a key that proves nobody logs key-unknown with actor ?", got == "" and len(ls) == 1 and (ls[0]["actor"], ls[0]["reason"], ls[0]["detail"]) == ("?", ak.KEY_UNKNOWN, {"claimed": "someone"}) and bogus not in json.dumps(ls), ls)
    n2 = len(mlines()); ak.verify("update", {"sender": "Bad Name (script)"}, {H: KEY})
    check(f"{m}: a claimed sender that is no name is kept as ?", mlines()[n2:][0]["detail"] == {"claimed": "?"}, mlines()[n2:])
    n3 = len(mlines()); ak.verify("update", {"sender": "x"}, {H: "\udc80"})
    check(f"{m}: a key that cannot be hashed logs key-unknown and raises nothing", len(mlines()) == n3 + 1)
class _Boom:
    def get(self, *_): raise RuntimeError("boom")
set_mode(ak.OBSERVE); err = io.StringIO()
with contextlib.redirect_stderr(err): got = ak.verify("update", {"sender": "x"}, _Boom())
check("a fault of the check verifies nobody with one stderr line", got == "" and err.getvalue().startswith("agent keys: key not checked for update"), err.getvalue())
seen = []
async def drive2(tool, args, headers):
    async def nxt(ctx): seen.append(ak.verified()); return "result"
    ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=tool, arguments=args))
    _mw.get_http_headers = lambda include=None: headers
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try: return "ok", await _mw._AgentKeys().on_call_tool(ctx, nxt)
        except ToolError as e: return "refused", str(e)
_real_headers = _mw.get_http_headers
ak._cache = (10 ** 12, WORLD); ak.time.monotonic = lambda: 10 ** 12 + 1      # the fixture world again for the tool's own check
try:
    set_mode("observe"); n = len(mlines())
    check("middleware: the tool sees the verified agent, the variable is reset after, and a mismatch is logged but the call runs",
          asyncio.run(drive2("update", {"sender": "team-back"}, {H: KEY})) == ("ok", "result") and seen == ["home-front"] and ak.verified() == "" and len(mlines()) == n + 1, (seen, len(mlines()) - n))
    seen.clear(); st = asyncio.run(drive2("update", {"sender": "home-front"}, {}))
    check("middleware: no key leaves the verified agent empty", st == ("ok", "result") and seen == [""])
    set_mode("off"); seen.clear(); n = len(mlines())
    asyncio.run(drive2("update", {"sender": "team-back"}, {H: KEY}))
    check("middleware, off: no agent is kept and no line written", seen == [""] and len(mlines()) == n)
    set_mode("enforce"); seen.clear(); n = len(mlines())
    st = asyncio.run(drive2("update", {"sender": "other-bot", "item_id": "1"}, {H: KEY}))
    check("middleware, enforce: a key never refuses a call; the claimed-sender rule alone does, as before", st[0] == "refused" and "another board" in st[1] and seen == [])
    st = asyncio.run(drive2("update", {"sender": "team-back"}, {H: KEY}))
    check("middleware, enforce: a key that proves another agent than a sender of the board's own is not refused", st == ("ok", "result") and seen == ["home-front"])
finally:
    _mw.get_http_headers = _real_headers; ak.time.monotonic = _orig_mono
check("the docs name the header, both reasons and the event", all(w in (pathlib.Path(STACK) / "docs/configuration-integrations.md").read_text(encoding="utf-8") for w in ("X-Stackshot-Agent-Key", "agent_key_mismatch", "sender-differs", "key-unknown", "header_up")))

# 10  stamp  stage four: the verified agent is recorded where the sender already goes (an item's writer stamp, a message-log row), and only then
from stackshot.service import writes as _writes, messaging as _msg
def stamped(verified_agent, item=None, writer="home-front", author=None):
    item = {} if item is None else item
    tok = ak.VERIFIED.set(verified_agent)
    try: _writes.record_writer(item, writer, author)
    finally: ak.VERIFIED.reset(tok)
    return item
check("stamp: a keyed write records the verified agent beside the writer, whatever sender it wrote", stamped("team-back").get("written_by_verified") == "team-back" and stamped("team-back").get("written_by") == "home-front")
check("stamp: an owner's board answer keeps the same field rule", stamped("team-back", author=("Oliver", "board")).get("written_by_verified") == "team-back")
check("stamp: a write with no key adds no field, and clears an earlier one", "written_by_verified" not in stamped("") and "written_by_verified" not in stamped("", {"written_by_verified": "team-back"}))
check("stamp: a server save with no writer leaves the item, the field included, as it was", stamped("team-back", {"written_by_verified": "old-name"}, writer="") == {"written_by_verified": "old-name"})
check("stamp: a message-log row carries `verified` for a keyed call and no key of it otherwise", (lambda t: (_msg._id_fields().get("verified"), ak.VERIFIED.reset(t))[0])(ak.VERIFIED.set("team-back")) == "team-back" and "verified" not in _msg._id_fields())
set_mode("off"); n = len(mlines())
seen_off = []
async def _nxt(ctx): seen_off.append((ak.verified(), stamped(ak.verified()), _msg._id_fields())); return "r"
_mw.get_http_headers = lambda include=None: {H: KEY}
try: asyncio.run(_mw._AgentKeys().on_call_tool(types.SimpleNamespace(message=types.SimpleNamespace(name="update", arguments={"sender": "team-back"})), _nxt))
finally: _mw.get_http_headers = _real_headers
check("stamp, off: a key on the call changes no item and no message row", seen_off and seen_off[0][0] == "" and "written_by_verified" not in seen_off[0][1] and "verified" not in seen_off[0][2], seen_off)
check("stamp: the docs name both fields", all(w in (pathlib.Path(STACK) / "docs/configuration-integrations.md").read_text(encoding="utf-8") for w in ("written_by_verified", "messages.jsonl")))

# 11 notes  a message is how a note reaches another board's agents, so the check does not judge it as a write on this board
ak._cache = (10 ** 12, WORLD); ak.time.monotonic = lambda: 10 ** 12 + 1
try:
    for m in (ak.OBSERVE, ak.ENFORCE):
        set_mode(m); before = len(lines())
        e, _ = run_check("message", {"sender": "other-bot", "to": "team-back", "text": SECRET})
        got = [(r["outcome"], r["tool"], r["board"], r["actor"], r["reason"]) for r in lines()[before:]]
        check(f"{m}: a message by an agent of another board is not refused", e == "", e)
        check(f"{m}: it is logged once, as observed", got == [("observed", "message", "main", "other-bot", "cross-board-message")], got)
        check(f"{m}: middleware: the message goes on to the tool", asyncio.run(drive("message", {"sender": "other-bot", "to": "team-back", "text": "x"})) == ("ok", "result", [1]))
        for tool in ("create", "update", "complete", "route"):
            before = len(lines())
            e, _ = run_check(tool, {"sender": "other-bot"})
            got = [(r["outcome"], r["reason"]) for r in lines()[before:]]
            want = ("belongs to another board" in e and got == []) if m == ak.ENFORCE else (e == "" and got == [("refused", ak.OTHER_BOARD)])
            check(f"{m}: {tool} by an agent of another board is judged as before", want, (e, got))
        before = len(lines())
        e, _ = run_check("message", {"sender": "nobody-here", "to": "team-back"})
        got = [(r["outcome"], r["reason"]) for r in lines()[before:]]
        want = ("not a registered agent" in e and got == []) if m == ak.ENFORCE else (e == "" and got == [("refused", ak.UNKNOWN_SENDER)])
        check(f"{m}: a message by a sender the roster lists nowhere is judged as before", want, (e, got))
finally:
    ak.time.monotonic = _orig_mono

# 12 key rules  `no_key_log_from` and `wrong_key_log_from`: three full days of logging after the day each names, then refusal
ZONE = zoneinfo.ZoneInfo("Asia/Dubai")
# the faked days are of the month after the real one: the log is a file per month and `lines_of` counts through them in name order, so a faked month never sorts before the lines already written
BASE = (dt.datetime.now(ZONE).replace(day=1) + dt.timedelta(days=32)).replace(day=1)
def day_of(day): return (BASE + dt.timedelta(days=day - 1)).date().isoformat()
def at(day, hour=12, minute=0): return (BASE + dt.timedelta(days=day - 1)).replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()
def set_rules(m, no_key=None, wrong_key=None):
    tab = {"mode": m, "no_key_log_from": no_key, "wrong_key_log_from": wrong_key}
    _cfg.CFG["agent_keys"] = {k: v for k, v in tab.items() if v is not None}
def judged(args, proven="", tool="update", signed="", world=WORLD):
    """(the ToolError text or "", the new (event, outcome, actor, reason, detail) lines)"""
    before = {e: len(lines_of(e)) for e in (ak.EVENT, ak.REFUSED_EVENT)}
    err = io.StringIO(); text = ""
    with contextlib.redirect_stderr(err):
        try: ak.check(tool, args, world=lambda: world, proven=proven, signed=signed)
        except ToolError as e: text = str(e)
    new = [r for e, n in before.items() for r in lines_of(e)[n:]]
    return text, [(r["event"], r["outcome"], r["actor"], r["reason"], r.get("detail")) for r in new]

KEYLESS = {"sender": "home-front", "item_id": "1", "subject": SECRET}
WRONG = {"sender": "team-back", "item_id": "1", "subject": SECRET}
UNTIL = {"refused_from": day_of(14)}
_real_time = ak.time.time
try:
    ak.time.time = lambda: at(30)
    for m in (ak.OBSERVE, ak.ENFORCE):
        set_rules(m)
        check(f"{m}, no date: a write with no key and one with another agent's key pass with no line, as before", judged(KEYLESS) == ("", []) and judged(WRONG, proven="home-front") == ("", []))
        set_rules(m, day_of(10), day_of(10))
        for when, label in ((at(10), "the day named"), (at(13, 23, 59), "the end of the third full day")):
            ak.time.time = lambda: when
            got = judged(KEYLESS)
            check(f"{m}, {label}: a write with no key goes through, and its line says from when it is refused",
                  got == ("", [(ak.EVENT, "observed", "home-front", ak.NO_KEY, UNTIL)]), got)
            got = judged(WRONG, proven="home-front")
            check(f"{m}, {label}: a write with another agent's key goes through, and its line says from when it is refused",
                  got == ("", [(ak.EVENT, "observed", "home-front", ak.SENDER_DIFFERS, {"claimed": "team-back", **UNTIL})]), got)
        ak.time.time = lambda: at(14, 0, 0)
        e, got = judged(KEYLESS)
        check(f"{m}, the fourth day from its first minute: a write with no key is refused and logged, with no argument text",
              "no agent key" in e and got == [(ak.REFUSED_EVENT, "refused", "home-front", ak.NO_KEY, None)] and SECRET not in json.dumps(lines_of(ak.REFUSED_EVENT)), (e, got))
        e, got = judged(WRONG, proven="home-front")
        check(f"{m}, the fourth day: a write with another agent's key is refused, naming both, and logged",
              "home-front" in e and "team-back" in e and got == [(ak.REFUSED_EVENT, "refused", "home-front", ak.SENDER_DIFFERS, {"claimed": "team-back"})], (e, got))
        for label, args, proven, tool, signed in (
                ("a key that proves the sender", KEYLESS, "home-front", "update", ""),
                ("an agent signed in by its key", KEYLESS, "home-front", "update", "home-front"),
                ("the personal board's user agent with no key", {"sender": "User-Agent"}, "", "update", ""),
                ("a member of the board with no key", {"sender": "Oliver"}, "", "update", ""),
                ("a message from another board's agent", {"sender": "other-bot", "to": "team-back"}, "", "message", ""),
                ("a read", KEYLESS, "", "get", ""),
                ("a call with no sender", {"item_id": "1"}, "", "update", "")):
            e, got = judged(args, proven=proven, tool=tool, signed=signed)
            check(f"{m}, after the three days: {label} is not held to the key rules", e == "" and not [x for x in got if x[3] in (ak.NO_KEY, ak.SENDER_DIFFERS)], (e, got))
        set_rules(m, no_key=day_of(10))
        check(f"{m}: the no-key date alone leaves a write with another agent's key alone", judged(WRONG, proven="home-front") == ("", []) and "no agent key" in judged(KEYLESS)[0])
        set_rules(m, wrong_key=day_of(10))
        check(f"{m}: the wrong-key date alone leaves a write with no key alone", judged(KEYLESS) == ("", []) and "belongs to" in judged(WRONG, proven="home-front")[0])
    set_rules(ak.OFF, day_of(10), day_of(10))
    check("off: the dates do nothing", judged(KEYLESS) == ("", []) and judged(WRONG, proven="home-front") == ("", []))
    for bad in ("2026-13-01", "soon", "20261210", 20261210, ""):
        set_rules(ak.OBSERVE, bad, bad)
        said = [n for n in _notes.notes(_cfg.CFG) if "[agent_keys]" in n]
        check(f"a value {bad!r} that is no date switches no rule on and each key is named by a config note",
              judged(KEYLESS) == ("", []) and len(said) == 2 and "no_key_log_from" in said[0] and "wrong_key_log_from" in said[1], said)
    set_rules(ak.ENFORCE, day_of(10))
    _zone = _cfg.CFG["instance"]["timezone"]; _cfg.CFG["instance"]["timezone"] = "No/Where"
    try:
        check("a fault of a key rule lets the write through, and the sender rule still refuses",
              judged(KEYLESS) == ("", []) and "another board" in judged({"sender": "other-bot"})[0])
    finally:
        _cfg.CFG["instance"]["timezone"] = _zone
    set_rules(ak.OBSERVE, day_of(10), day_of(10))
    class _NoStore:
        def get(self, *_): raise RuntimeError("the key store cannot be read")
    with contextlib.redirect_stderr(io.StringIO()): unread = ak.verify("update", {"sender": "team-back"}, _NoStore())
    check("a key that could not be checked is not read as no key", judged(KEYLESS, proven=unread) == ("", []), judged(KEYLESS, proven=unread))
    check("a date makes no config note", not [n for n in _notes.notes(_cfg.CFG) if "[agent_keys]" in n])

    # the middleware hands the check what the key proves
    ak._cache = (10 ** 12, WORLD); ak.time.monotonic = lambda: 10 ** 12 + 1
    _mw.get_http_headers = lambda include=None: {}
    st = asyncio.run(drive("update", dict(KEYLESS)))
    check("middleware: a write with no key after the three days is refused and the tool does not run", st[0] == "refused" and "no agent key" in st[1] and st[2] == [], st)
    _mw.get_http_headers = lambda include=None: {H: KEY}
    st = asyncio.run(drive("update", dict(KEYLESS)))
    check("middleware: the same write with its agent's key runs", st == ("ok", "result", [1]), st)
    st = asyncio.run(drive("update", dict(WRONG)))
    check("middleware: a write with another agent's key is refused and the tool does not run", st[0] == "refused" and "belongs to" in st[1] and st[2] == [], st)
finally:
    ak.time.time = _real_time; ak.time.monotonic = _orig_mono; _mw.get_http_headers = _real_headers
# 13 session ids  a sender that is a session id of the key's own agent is that agent; an unquoted date switches a rule on
from stackshot.fleet import sessions_registry as _sr
OWN, THEIRS, FRESH, NOBODY = (f"00000000-0000-4000-8000-00000000000{c}" for c in "abcd")
CSE = {k: "cse_" + str(i) * 24 for i, k in enumerate(("own", "fresh", "theirs", "nobody", "shared", "stale"))}
REG = T / "sala/a/session-registry.json"; REG.parent.mkdir(parents=True, exist_ok=True)
REG.write_text(json.dumps({"schema": 1, "machine": "a", "sessions": {i: {"id": i, "name": n, "state": "live", "transcripts": [{"id": t}]} for i, n, t in (
    ("10000000-0000-4000-8000-000000000001", "home-front", OWN), ("10000000-0000-4000-8000-000000000002", "team-back", THEIRS))}}), encoding="utf-8"); _sr.reset()
class Fleet(dict):      # the fleet view: a fresh transcript of home-front that the registry does not list yet
    by_name = {"home-front": FRESH}
_real_names = ak._anc.names
ak._anc.names = lambda: Fleet({FRESH: "home-front"})
IDS = dataclasses.replace(WORLD, names_of_id=ak._names_of_id)      # as load_world has it
from stackshot.fleet import clients as _clients
def report(uuid, bridge):      # a machine's report spells the cloud session `session_…`; the session names itself `cse_…`
    return {"uuid": uuid, **({} if bridge is None else {"bridge": bridge.replace("cse_", "session_")})}
_clients.checkin("example-box", [report(OWN, CSE["own"]), report(THEIRS, CSE["theirs"])])
_clients.register("example-box", report(FRESH, CSE["fresh"]))
_clients.checkin("example-box", [report(OWN, None), report(THEIRS, ""), report(FRESH, "")])      # a later report with no bridge
try:
    ak.time.time = lambda: at(14, 0, 0)
    set_rules(ak.OBSERVE, wrong_key=day_of(10))
    for label, sender in (("a transcript id the registry holds", OWN), ("a transcript id only the fleet view holds", FRESH),
                          ("its cloud session id", CSE["own"]), ("the cloud session id of a pane only the fleet view holds", CSE["fresh"])):
        got = judged({"sender": sender}, proven="home-front", world=IDS)
        check(f"the key's own agent by {label} is not refused", got == ("", []), got)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try: signed = ak.sign("update", {"sender": sender}, "home-front")
            except ToolError as e: signed = str(e)
        check(f"a signed-in agent by {label} writes as itself", signed == {"sender": "home-front"}, signed)
    for label, sender in (("another agent's session id", THEIRS), ("a session id nothing maps", NOBODY),
                          ("another agent's cloud session id", CSE["theirs"]), ("a cloud session id no report names", CSE["nobody"])):
        e, got = judged({"sender": sender}, proven="home-front", world=IDS)
        check(f"{label} is refused, and the line keeps the id",
              "belongs to home-front" in e and [x for x in got if x[0] == ak.REFUSED_EVENT] == [(ak.REFUSED_EVENT, "refused", "home-front", ak.SENDER_DIFFERS, {"claimed": sender})], (e, got))
    for label, bridge, uuids, ok in (("an earlier transcript no list names shares it", CSE["stale"], (OWN, NOBODY), True), ("two agents' panes both name it", CSE["shared"], (OWN, THEIRS), False)):
        for u in uuids:
            _clients.register("example-box", report(u, bridge))
        e, got = judged({"sender": bridge}, proven="home-front", world=IDS)
        check(f"a cloud session id: {label}: " + ("the agent's" if ok else "refused"), (e, got) == ("", []) if ok else "belongs to home-front" in e, (e, got))
    set_rules(ak.OBSERVE)
    for text, on in ((day_of(10), True), (day_of(10) + "T00:00:00", False)):
        _cfg.CFG["agent_keys"]["no_key_log_from"] = tomllib.loads(f"d = {text}")["d"]
        e, got = judged(KEYLESS)
        said = [n for n in _notes.notes(_cfg.CFG) if "[agent_keys]" in n]
        check(f"the unquoted TOML value {text} " + ("switches the rule on with no note" if on else "is no date: the rule is off and a note says so"),
              ("no agent key" in e and not said) if on else (e == "" and len(said) == 1), (e, said))
    # 14 the bridge is logged  a row's bridge that changes, and a cse_ writer a write is taken by through it
    def moved(): return [(r["actor"], r["detail"]) for r in lines_of("session_bridge") if r["detail"]["uuid"] == NOBODY]
    with contextlib.redirect_stderr(io.StringIO()):
        for bridge in (CSE["nobody"], CSE["own"], CSE["own"], None, ""):      # section 13 left NOBODY on the stale bridge
            _clients.register("example-box", report(NOBODY, bridge))
        _clients.register("example-box", {"uuid": NOBODY, "bridge": CSE["own"]})      # the other spelling of the same session
        _clients.checkin("example-box", [{"uuid": NOBODY, "name": "team-back", "bridge": "not a session id"}])
    check("a changed bridge is one line with the ids and the agent; a repeat, the other spelling and no bridge are none",
          moved()[-3:] == [("?", {"uuid": NOBODY, "from": CSE["stale"], "to": CSE["nobody"]}), ("?", {"uuid": NOBODY, "from": CSE["nobody"], "to": CSE["own"]}),
                           ("team-back", {"uuid": NOBODY, "from": CSE["own"], "to": "?"})] and "not a session id" not in json.dumps(moved()), moved())
    _clients.register("example-box", report(OWN, CSE["own"]))
    set_rules(ak.OBSERVE)
    _real_world, _real_agent = ak.load_world, _mw._oauth._agent
    ak.load_world = lambda: IDS
    def through(sender, key="", signed="", tool="update"):
        _mw._oauth._agent = lambda: signed
        n = len(lines_of("agent_key_bridge"))
        asyncio.run(drive2(tool, {"item_id": "1", "sender": sender}, {H: key} if key else {}))
        return [(r["actor"], r["board"], r.get("tool"), r["detail"]) for r in lines_of("agent_key_bridge")[n:]]
    try:
        one = [("home-front", "main", "update", {"claimed": CSE["own"]})]
        for label, kw in (("with its key", {"key": KEY}), ("with no key", {}), ("by a signed-in agent", {"signed": "home-front"})):
            got = through(CSE["own"], **kw)
            check(f"a write {label} by a cloud session id is one line", got == one, got)
        for label, sender, kw in (("a name", "home-front", {"key": KEY}), ("a read", CSE["own"], {"tool": "get"}), ("another agent's key", CSE["theirs"], {"key": KEY}),
                                  ("an id no report names", CSE["nobody"], {}), ("a refused sign-in", CSE["theirs"], {"signed": "home-front"})):
            got = through(sender, **kw)
            check(f"{label}: no line for the bridge", got == [], got)
        check("no line holds a key", KEY not in json.dumps(lines_of("agent_key_bridge") + lines_of("session_bridge")))
    finally:
        ak.load_world, _mw._oauth._agent, _mw.get_http_headers = _real_world, _real_agent, _real_headers
finally:
    ak.time.time = _real_time; ak._anc.names = _real_names; REG.unlink(); _sr.reset()

check("the docs name both keys",all(w in (pathlib.Path(STACK) / "docs/configuration-integrations.md").read_text(encoding="utf-8") for w in ("no_key_log_from", "wrong_key_log_from")))

print(("ok" if not fails else "FAILED") + f": agent keys shadow scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
os._exit(1 if fails else 0)
