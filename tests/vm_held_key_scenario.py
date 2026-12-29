"""Scenario test for an agent key marked VM-held when it is issued (service/agent_key_store.py `mark_of`, service/vm_held.py). The real tools through the real server's middleware, on a scratch board; no network, no live board.

  1  refused   a member's step is not ticked, dropped or reworded; a decision and its ask are not answered, cleared or closed; no member words on any tool that takes them; another agent's item is not edited or completed;
               no tool or argument outside the list
  2  allowed   its own items with nothing of a member's open are updated and completed, it creates an item and sends a message as itself; a member's step that carries the member's note is judged by it (done), never reworded
  3  mark      the issuing side sets it, no call changes it, a key whose mark cannot be read is refused, and a rewritten or restored store keeps it; issuing without saying which kind is refused
  4  others    an ordinary key, and a key from before the marks, meet none of this

    tests/run-suite vm_held_key          -> exit 0 / 1"""
import asyncio, contextlib, io, json, os, pathlib, re, sys, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="vmheldkey-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH", "STACKSHOT_KEY_MARK", "STACKSHOT_KEY_SESSION"): os.environ.pop(k, None)
toml = _instance.set_emails(_instance.apply(_instance.base_toml()), ["pat@example.org"])
toml, n = re.subn(r"(?m)^debounce_seconds = \d+", "debounce_seconds = 3600", toml); assert n == 1, "debounce_seconds"
_env.write(tmp, toml, rulebook=False, rules=False, sessions="sala")
os.environ["STACKSHOT_FLEET_DIR"] = f"{tmp}/fleet"
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": "home-agent", "machine": "a", "seen": 4102444800}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-agent", "status": "active"}}}))
(T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Alpha\nstatus: active\n---\n\n# Alpha\n")      # a registry rebuild reads the pages again
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="scratch", FASTMCP_HOME=str(T / "fastmcp"))
import fastmcp.server.dependencies as _dep
from stackshot.core import config as _cfg, frontdoor_identity as ident
from stackshot.service import agent_keys as ak, agent_key_store as ks, vm_held, tool_access as _acc
from stackshot.tools import agent_keys as agent_keys_tool
from stackshot.web.auth import oauth as _oauth
from stackshot.web import server as _server, middleware as _mw

ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

ME, THEM, STORE = "home-front", "home-agent", T / "state" / ks.FILE
ks.board_name = lambda: "main"
_cfg.CFG["agent_keys"] = {"mode": "enforce"}
ak.load_world = lambda: ak.World(board="main", board_of={ME: "main", THEM: "main"}.get, is_person=lambda w: False)
MEMBER = _oauth._members.members()[0].name
SAID = [{"tag": "Acked-by", "quote": "yes", "msg": "u1", "session": ME}]
mcp = _server.mcp

GOAL = "- Goal: A thing, finished when it works"
def put(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": GOAL, "status": "open", "updated": time.time() - 3600,
                                                     "metadata": {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/alpha", **meta}}), encoding="utf-8")
def stored(i): return (T / f"store/a/{i}.json").read_text(encoding="utf-8")
def raw_log(): return "".join(f.read_text(encoding="utf-8") for f in sorted((T / "state/access").glob("*.jsonl")))
def refusals(): return [r for r in map(json.loads, raw_log().splitlines()) if r["event"] == ident.AGENT_REFUSED_EVENT and r["reason"] == vm_held.RULE]

def as_key(key):
    claims = getattr(ak.sign_in(key), "__dict__", None)
    claims = {"via": ident.KEY_VIA, **claims} if claims else {"via": ident.KEY_VIA, "agent": ME, "board": "main", "sid": "1"}
    _dep.get_access_token = lambda: types.SimpleNamespace(claims=claims, client_id="test", scopes=[])
def call(name, args):
    """"" for a call that succeeded, else the refusal or error text"""
    try:
        r = asyncio.run(mcp.call_tool(name, dict(args)))
    except Exception as e:  # noqa: BLE001 — whatever stops the call is its answer
        return str(e) or e.__class__.__name__
    return str(r) if getattr(r, "is_error", False) else ""

def held_key(): return ks.issue(ME, mark=ks.VM_HELD)

# ---- 1 refused
KEY = held_key(); as_key(KEY)

def refused(label, name, args, ids=(), want="VM-held"):
    before = [stored(i) for i in ids]; n = len(refusals())
    e = call(name, args)
    check(f"refused: {label}", want in e and "Refused" in e, e)
    check(f"refused: {label}: nothing is written", [stored(i) for i in ids] == before)
    check(f"refused: {label}: one log line", len(refusals()) == n + 1, len(refusals()) - n)

put(1, mover=ME, next=f"{MEMBER}: look at the thing\n{ME}: build it")
put(2, mover=ME, next=f"{ME}: build it", needs=["decision"], ask="Which of the two?", options=["one", "two"])
for label, args in (("tick a member's step", {"done": [1]}), ("drop a member's step", {"dropped": [1]}), ("reword a member's step", {"reword": {"1": f"{MEMBER}: something else"}}),
                    ("replace the steps", {"clear_next": True}), ("change the item while a member's step is open", {"subject": "[home] another outcome"})):
    refused(label, "update", {"item_id": "a1", **args}, [1])
refused("complete an item with a member's step open", "complete", {"item_id": "a1", "outcome": "done", "outcome_text": "it works"}, [1])
for label, args in (("clear a decision", {"clear_needs": True}), ("clear its ask", {"clear_ask": True}), ("change its ask", {"ask": "Another question?"}), ("take the decision off the member", {"mover": ME, "status": "in_progress"})):
    refused(label, "update", {"item_id": "a2", **args}, [2])
refused("close a decision", "complete", {"item_id": "a2", "outcome": "done", "outcome_text": "it works"}, [2])
refused("confirm an item", "confirm", {"item_id": "a2"}, [2])

put(3, mover=ME, next=f"{ME}: build it")
for tool, args in (("create", {"subject": "A new thing works", "project": "projects/alpha", "said": SAID}), ("update", {"item_id": "a3", "said": SAID}),
                   ("update", {"item_id": "a3", "said": json.dumps(SAID)}), ("complete", {"item_id": "a3", "outcome": "done", "outcome_text": "it works", "said": SAID})):
    refused(f"a member's words on {tool} ({type(args['said']).__name__})", tool, args, [3], want="member's words")

put(4, mover=THEM, next=f"{THEM}: build it")
for label, tool, args in (("edit another agent's item", "update", {"item_id": "a4", "subject": "[home] mine now"}), ("take another agent's item", "update", {"item_id": "a4", "mover": ME}),
                          ("complete another agent's item", "complete", {"item_id": "a4", "outcome": "done", "outcome_text": "it works"})):
    refused(label, tool, args, [4])

put(5, mover=ME, next=f"{MEMBER}: look at the thing\n{ME}: build it", step_log=[])
d = json.loads(stored(5)); d["metadata"]["next"] = f"{ME}: build it"; d["metadata"]["said"] = [{"tag": "Acked-by", "quote": "go on"}]; (T / "store/a/5.json").write_text(json.dumps(d))
refused("clear the words stored as a member's", "update", {"item_id": "a5", "said": [], "clear_next": True, "clear_needs": True, "anchors": ["x"]}, [5], want="VM-held")

for tool, args in (("route", {"to": THEM}), ("invite", {"email": "x@example.org"}), ("bump_versions", {}), ("canvas", {"action": "add"}), ("anchors", {"project": "projects/alpha", "add": ["https://github.com/o/r/pull/1"]})):
    if tool in {t.name for t in asyncio.run(mcp.list_tools(run_middleware=False))}:
        refused(f"{tool} is not open", tool, args)
try:
    vm_held.limit(ME, "a_tool_added_later", {}); got = ""
except Exception as e:  # noqa: BLE001
    got = str(e)
check("refused: a tool nobody listed", "a_tool_added_later is not open" in got, got)
refused("an argument nobody listed", "update", {"item_id": "a3", "rank": 1}, [3])
text = call("update", {"item_id": "a1", "done": [1]})
check("the refusal says what to do instead", "outside the VM" in text and "board" in text, text)
check("no key is in the log", KEY not in raw_log() and KEY[4:14] not in raw_log() and ks.hash_key(KEY) not in raw_log())

# ---- 1b anchors, by name: add and remove, on another agent's item and on one with something of a member's open
URL = "https://github.com/o/r/pull/1"
def store(): return {str(f.relative_to(T / "store")): f.read_bytes() for f in sorted((T / "store").rglob("*")) if f.is_file()}
for why, gid in (("another agent's item", "a4"), ("an item with a member's step open", "a1"), ("an item with a decision open", "a2")):
    for verb in ("add", "remove"):
        before = store()
        e = call("anchors", {"project": "projects/alpha", "items": [gid], verb: [URL]})
        check(f"anchors: {verb} on {why} is refused", "Refused" in e and "VM-held" in e and store() == before, e)
    e = call("update", {"item_id": gid, "anchors": [URL]})
    check(f"anchors: the update tool's anchors on {why} is refused", "Refused" in e and "VM-held" in e and store() == before, e)

# ---- 1c no write under another name, on every write tool that takes a sender
listed = {t.name: t for t in asyncio.run(mcp.list_tools(run_middleware=False))}
TAKES = sorted(n for n, t in listed.items() if "sender" in (t.parameters.get("properties") or {}) and _acc.TOOL_CLASS.get(n, _acc.WRITE) != _acc.READ)
ARGS = {"create": {"subject": "A thing made under another name works", "project": "projects/alpha", "description": GOAL}, "update": {"item_id": "a3", "description": GOAL}, "complete": {"item_id": "a3"},
        "message": {"to": THEM, "text": "is it built?", "question": True}, "confirm": {"item_id": "a3"}, "route": {"to": THEM, "text": "hello"}, "canvas": {"action": "add"}}
check("sender: every write tool that takes one has a call here", set(TAKES) == set(ARGS), (TAKES, sorted(ARGS)))
for who in (THEM, MEMBER):
    for name in TAKES:
        before = store()
        e = call(name, {**ARGS[name], "sender": who})
        check(f"sender: {name} as {who} is refused", "Refused" in e and store() == before, e)
for name, args in (("create", {"owner": THEM}), ("update", {"work": {"text": "looking", "state": "doing", "agent": THEM}})):
    before = store(); e = call(name, {**ARGS[name], **args}); check(f"sender: {name} naming another in {sorted(args)} is refused", "signed in as the agent" in e and store() == before, e)
# the same key in the header of another sign-in (a member's here)
real_headers = _mw.get_http_headers
_mw.get_http_headers = lambda include=None: {ak.HEADER: KEY}
_dep.get_access_token = lambda: types.SimpleNamespace(claims={"email": "pat@example.org", "via": "google"}, client_id="test", scopes=[])
try:
    for name in TAKES:
        before = store(); e = call(name, {**ARGS[name], "sender": THEM}); check(f"sender, header key: {name} as {THEM} is refused", "Refused" in e and store() == before, e)
    before = store(); e = call("update", {"item_id": "a4", "description": GOAL, "sender": ME}); check("header key: the limit holds for it too", "VM-held" in e and store() == before, e)
finally:
    _mw.get_http_headers = real_headers
as_key(KEY)

# ---- 2 allowed
DONE = {"outcome": "done", "reason": "it works and nothing is left", "outcome_text": "- It works", "sender": ME}
def allowed(label, name, args):
    e = call(name, args); check(f"allowed: {label}", e == "", e)
allowed("update its own item", "update", {"item_id": "a3", "description": GOAL + "\n- checked twice"})
allowed("create an item", "create", {"subject": "A new thing works", "project": "projects/alpha", "description": GOAL, "goal": "A thing, finished when it works", "next": f"{ME}: build it", "sender": ME})
e = call("message", {"to": THEM, "text": "the thing is built"}); check("allowed: send a message as itself", "VM-held" not in e, e)
allowed("read an item another agent moves", "get", {"item_id": "a4"})
allowed("complete its own item", "complete", {"item_id": "a3", **DONE})
check("allowed: the completion is stored", json.loads(stored(3))["status"] == "completed", stored(3))
e = call("update", {"item_id": "a4", "sender": THEM}); check("it still writes under no other name", "signed in as the agent" in e, e)

# ---- 2a a member's step that carries the member's note: the agent that moves the item judges the note, and changes nothing else of the step
NOTED = {"owner_step": f"{MEMBER}: look at the thing", "next": f"{MEMBER}: look at the thing\n{ME}: build it", "mover": ME}
def noted(i, **rec): put(i, **NOTED, noted_step={"step": "look at the thing", "step_lines": None, "who": MEMBER, "armed": False, "line": True, "note": '"the thing answers"', "at": time.time() - 60, **rec})
def first(i): return next((s for s in json.loads(stored(i))["metadata"].get("steps") or [] if "look at the thing" in s["text"]), {})
noted(10)
allowed("update an item whose member's step carries a note", "update", {"item_id": "a10", "description": GOAL + "\n- checked twice"})
check("allowed: that update leaves the member's step open", first(10).get("status", "open") == "open" and "noted_step" in json.loads(stored(10))["metadata"], stored(10))
e = call("update", {"item_id": "a10", "reword": {"1": f"{MEMBER}: something else is approved"}}); check("a noted step keeps its words", "own step" in e and "something else" not in stored(10), e or stored(10))
allowed("mark the noted step done", "update", {"item_id": "a10", "done": [1]})
check("allowed: the step shows the member's note, as the member's", (first(10).get("status"), first(10).get("by"), '"the thing answers"' in first(10).get("text", "")) == ("done", MEMBER, True), first(10))
noted(11, armed=True, note="")
refused("tick a member's step parked on their words", "update", {"item_id": "a11", "done": [1]}, [11])

# ---- 2b an anchor is not added for a pull request an own step names
def anchored(): return (T / "store/anchors.json").read_text(encoding="utf-8")
PULL = "https://github.com/o/r/pull/"
allowed("create an item whose step names a pull request", "create", {"subject": "A second new thing works", "project": "projects/alpha", "description": GOAL, "goal": "A thing, finished when it works",
                                                                    "next": f"{ME}: read [the pull request]({PULL}21)", "sender": ME})
check("refused: create adds no anchor", PULL + "21" not in anchored(), anchored())
put(9, mover=ME, next=f"{ME}: build it")
allowed("name a pull request in an own step", "update", {"item_id": "a9", "next": f"{ME}: read [the pull request]({PULL}22)", "sender": ME})
check("refused: update adds no anchor", PULL + "22" not in anchored(), anchored())

# ---- 2c an open decision the agent raised itself: it may write it again (draft, ask, options); no other agent may, and no answer to the old text counts for the new one
from stackshot.service import answer as _answer_svc
from stackshot.web import answers as _web_answers
ASK = "Decide: send the draft to the vendor · Recommend: send · Stakes: a week of delay · By: no date"
ASK2 = "Decide: send the new draft to the vendor · Recommend: send · Stakes: a week of delay · By: no date"
OPTS = [{"label": "Send", "line": "The draft goes to the vendor.", "recommended": True}, {"label": "Hold", "line": "Nothing goes out.", "recommended": False}]
FRESH = {"ask": ASK2, "options": OPTS, "draft": "Hello, new text.", "happened": "The draft was out of date"}
def meta_at(i): return json.loads(stored(i))["metadata"]
def ref_of(i): return _web_answers._question_ref(json.loads(stored(i)))
def raise_decision(i):
    put(i, mover=ME, next=f"{ME}: build it")
    e = call("update", {"item_id": f"a{i}", "needs": "decision", "ask": ASK, "options": OPTS, "draft": "Hello, old text.", "sender": ME}); check(f"decision: a{i} is raised", e == "" and meta_at(i).get("ask") == ASK, e)
def answered(i, ref): return str(_answer_svc._answer(f"a{i}", "Send", "", "answer", "board", None, MEMBER, ref))
def revision_lines(): return [r for r in map(json.loads, raw_log().splitlines()) if r["event"] == "agent_key_allowed" and r["reason"] == vm_held.RULE]

as_key(held_key()); raise_decision(20); old_ref = ref_of(20); n = len(revision_lines())
for label, args in (("draft alone", {"draft": "Hello, new text."}), ("ask with no options", {"ask": ASK2, "draft": "Hello, new text."}), ("options alone", {"options": OPTS}),
                    ("withdraw the ask", {"ask": "none"}), ("withdraw the draft", {**FRESH, "draft": "none"})):
    refused(f"own decision, {label}", "update", {"item_id": "a20", **args}, [20])
for label, args in (("tick the step", {"done": [2]}), ("say the member's words", {"said": SAID}), ("change the title too", {"subject": "[home] another"}), ("take it off", {"clear_ask": True})):
    refused(f"own decision, {label}", "update", {"item_id": "a20", **FRESH, **args}, [20])
refused("own decision, confirm", "confirm", {"item_id": "a20"}, [20])
refused("own decision, complete", "complete", {"item_id": "a20", "outcome": "done", "outcome_text": "it works"}, [20])
e = call("update", {"item_id": "a20", "sender": ME, **FRESH}); check("own decision: the raiser writes it again", e == "", e)
m = meta_at(20)
check("own decision: the new text stands on the member's move", (m.get("ask"), m.get("draft"), "decision" in m.get("needs", [])) == (ASK2, "Hello, new text.", True), m)
check("own decision: one access line for the change", len(revision_lines()) == n + 1, len(revision_lines()) - n)
new_ref = ref_of(20)
before = stored(20); got = answered(20, old_ref); check("an answer for the old text is refused", "stale" in got.lower() and stored(20) == before, got)
got = answered(20, ""); check("an answer that names no question is refused after a revision", "stale" in got.lower() and stored(20) == before, got)
e = call("update", {"item_id": "a20", "sender": ME, **FRESH, "draft": "Hello, third text.", "happened": "The draft changed once more"}); check("own decision: the same ask with a new draft", e == "" and meta_at(20)["draft"] == "Hello, third text.", e)
got = answered(20, new_ref); check("…and the answer to the draft before it is refused", "stale" in got.lower(), got)
got = answered(20, ref_of(20)); check("the answer to the standing text counts", "stale" not in got.lower() and "decision" not in meta_at(20).get("needs", []), got)
before = stored(20); e = call("update", {"item_id": "a20", "sender": ME, **FRESH}); check("an answered decision is not written again", "VM-held" in e and stored(20) == before, e)

# no value the tool reads as a clear, or as anything outside the question, gets through; each rewrite says what happened and puts the question to the member anew
raise_decision(30)
e = call("update", {"item_id": "a30", "sender": ME, **FRESH, "draft_head": {"to": "vendor@example.org"}, "links": [{"label": "Offer", "url": "https://example.org/offer"}], "happened": "Named the recipient"})
check("own decision: recipient and link are written with it", e == "" and meta_at(30).get("draft_head") and meta_at(30).get("links"), e)
d = json.loads(stored(30)); d["metadata"].update(after=["a3"], observers=["pat"], tell_him=[ME]); (T / "store/a/30.json").write_text(json.dumps(d))
def untouched(label, extra, want_line=True):
    before = stored(30); n = len(refusals()); args = {"item_id": "a30", "sender": ME, **FRESH, "happened": f"Trying {label}", **extra}
    e = call("update", {k: v for k, v in args.items() if v is not Ellipsis})
    check(f"rewrite, {label}: refused", "Refused" in e if want_line else e != "", e)      # a value of the wrong type is refused by the schema, in its own words
    check(f"rewrite, {label}: nothing is written", stored(30) == before, stored(30))
    if want_line: check(f"rewrite, {label}: one log line", len(refusals()) == n + 1, len(refusals()) - n)
    check(f"rewrite, {label}: an answer naming no question records nothing", "stale" in answered(30, "").lower() and stored(30) == before)
for word in ("-", "clear", " NONE ", "  "):
    for key in ("ask", "draft", "options", "draft_head", "links", "happened"):
        untouched(f"{key}={word!r}", {key: word})
for key, value in (("options", []), ("options", ""), ("draft_head", {}), ("links", []), ("happened", ...), ("happened", "")):
    untouched(f"{key}={value!r}", {key: value})
for key, value in (("draft_head", False), ("links", 0), ("tell_him", []), ("draft_head", "{}"), ("draft_head", {"to": None}), ("links", "[]"), ("options", "[]")):
    untouched(f"{key}={value!r} (empty once read)", {key: value}, want_line=False)
for key, value in (("after", []), ("after", ""), ("observers", []), ("observers", ""), ("canvas", 0), ("canvas", False), ("done", []), ("needs", []), ("said", []), ("work", {}), ("anchors", [])):
    untouched(f"{key}={value!r}", {key: value})
before_asked = meta_at(30).get("asked_at") or []; time.sleep(0.01); t0 = time.time()
e = call("update", {"item_id": "a30", "sender": ME, **FRESH, "draft_head": {"to": "other@example.org"}, "happened": "The recipient changed", "after": None, "subject": "", "clear_due": False})
asked = meta_at(30).get("asked_at") or []
check("own decision: unsent defaults are no argument", e == "", e)
check("own decision: a rewrite puts the question to the member anew, once", len(asked) == len(before_asked) + 1 and asked[-1] >= t0, (before_asked, asked))
def last_line(i): return meta_at(i)["timeline"][-1]["text"]
check("own decision: what happened is on the timeline", last_line(30) == "Changed: recipients. The recipient changed", last_line(30))
def rewrite_line(label, said, want, **change):
    e = call("update", {"item_id": "a30", "sender": ME, **{**FRESH, "draft_head": meta_at(30)["draft_head"], **change}, "happened": said})
    check(f"timeline line, {label}", e == "" and last_line(30) == want, (e, last_line(30)))
head = meta_at(30)["draft_head"]
rewrite_line("a recipient changed under a misleading sentence", "Fixed a typo", "Changed: recipients. Fixed a typo", draft_head={**head, "to": "third@example.org"})
rewrite_line("every part", "Rewrote it", "Changed: question, choices, message text, recipients, subject, links. Rewrote it", ask=ASK, options=[OPTS[0], {**OPTS[1], "line": "Nothing is sent."}],
             draft="Hello, another text.", draft_head={"to": "fourth@example.org", "subject": "The offer"}, links=[{"label": "Offer", "url": "https://example.org/offer2"}])
rewrite_line("line breaks of the message alone", "Tidied", "Changed: message text. Tidied", ask=ASK, options=meta_at(30)["options"], draft="Hello,\nanother text.")
rewrite_line("nothing changed", "Asking again", "Nothing changed. Asking again", ask=ASK, options=meta_at(30)["options"], draft=meta_at(30)["draft"])
long = "A" * 160
e = call("update", {"item_id": "a30", "sender": ME, **{**FRESH, "ask": ASK, "options": meta_at(30)["options"], "draft": "Short.", "draft_head": meta_at(30)["draft_head"]}, "happened": long})
check("timeline line: a long sentence is cut, never the changed parts", e == "" and last_line(30).startswith("Changed: message text. AAA") and last_line(30).endswith("…") and len(last_line(30)) == 160, (e, last_line(30)))
untouched("the same long sentence again", {"happened": long, "ask": ASK, "options": meta_at(30)["options"], "draft": "Short."})
e = call("update", {"item_id": "a30", "sender": ME, **{**FRESH, "draft_head": meta_at(30)["draft_head"]}, "happened": "The recipient changed"}); check("timeline line: an older sentence may be said again", e == "", e)
untouched("the same sentence again", {"happened": "The recipient changed"}, want_line=True)

# another VM-held agent, and a decision another session raised on an item the agent moves
raise_decision(21)
ks.board_name = lambda: "main"
ak.load_world = lambda: ak.World(board="main", board_of={ME: "main", THEM: "main", "home-other": "main"}.get, is_person=lambda w: False)
as_key(ks.issue("home-other", mark=ks.VM_HELD))
refused("another VM agent's decision", "update", {"item_id": "a21", **FRESH}, [21])
as_key(ks.issue(ME, mark=ks.VM_HELD))
for i, rec in ((22, {"by": THEM}), (23, {"by": ME}), (24, None)):
    put(i, mover="the owner", then=ME, needs=["decision"], ask=ASK, options=OPTS, next=f"{ME}: build it", **({"ask_rec": {**rec, "at": time.time(), "text": ASK}} if rec else {}))
    refused(f"a decision the server did not record as this key's ({rec})", "update", {"item_id": f"a{i}", **FRESH}, [i])
put(26, mover="the owner", then=THEM, needs=["decision"], ask=ASK, options=OPTS, next=f"{ME}: build it", ask_rec={"by": ME, "key": ME, "at": time.time(), "text": ASK})
refused("its own decision on an item another session has taken over", "update", {"item_id": "a26", **FRESH}, [26])
# a session outside the VM changes the raised decision's draft under the same ask: it is that session's text now
raise_decision(25); as_key(ks.issue(THEM, mark=ks.ORDINARY))
e = call("update", {"item_id": "a25", "ask": ASK, "options": OPTS, "draft": "Their text.", "sender": THEM}); check("another session rewrites the draft", e == "" and meta_at(25)["draft"] == "Their text.", e)
as_key(ks.issue(ME, mark=ks.VM_HELD))
refused("a decision another session rewrote", "update", {"item_id": "a25", **FRESH}, [25])
# a decision raised by create is the creator's too; a completed item is nobody's to rewrite
e = call("create", {"subject": "A third new thing works", "project": "projects/alpha", "description": GOAL, "goal": "A thing, finished when it works", "needs": "decision", "ask": ASK, "options": OPTS, "draft": "Hello, old text.", "sender": ME})
made = next((p for p in (T / "store").glob("*/*.json") if "A third new thing" in p.read_text()), None)
made_id = f"{made.parent.name}{made.stem}" if made else ""
check("decision: created with it", e == "" and made is not None, e)
e = call("update", {"item_id": made_id, "sender": ME, **FRESH}); check("own decision: raised by create, written again", e == "" and json.loads(made.read_text())["metadata"].get("draft") == "Hello, new text.", e)
d = json.loads(made.read_text()); d["status"] = "completed"; made.write_text(json.dumps(d))
before = made.read_text(); e = call("update", {"item_id": made_id, "sender": ME, **FRESH, "draft": "Late."}); check("a completed item's decision is not rewritten", e != "" and made.read_text() == before, e)

# ---- 4 an ordinary key, and one from before the marks
def unlimited(label, key):
    as_key(key); put(6, mover=THEM, next=f"{ME}: build it"); put(7, mover=ME, next=f"{MEMBER}: look at the thing\n{ME}: build it")
    e = call("update", {"item_id": "a6", "description": GOAL + "\n- checked for both"}); check(f"{label}: edits another agent's item as before", e == "", e)
    e = call("complete", {"item_id": "a6", **DONE}); check(f"{label}: completes it as before", e == "", e)
    for tool, args in (("update", {"item_id": "a7", "done": [1]}), ("update", {"item_id": "a7", "said": SAID}), ("bump_versions", {}), ("route", {"to": THEM})):
        e = call(tool, args); check(f"{label}: {tool} {sorted(args)} is not limited", "VM-held" not in e, e)

PLAIN = ks.issue(ME, mark=ks.ORDINARY); unlimited("ordinary", PLAIN)
since = float((T / "state" / ks.SINCE_FILE).read_text())
def rewrite(**change):
    doc = json.loads(STORE.read_text()); e = doc["keys"][ME]
    for k, v in change.items():
        if v is None: e.pop(k, None)
        else: e[k] = v
    STORE.write_text(json.dumps(doc))
OLD = ks.issue(ME, mark=ks.ORDINARY); rewrite(mark=None, created=since - 100)
check("a key from before the marks signs in, unmarked", (got := ak.sign_in(OLD)) is not None and not got.vm_held, got)
unlimited("before the marks", OLD)

# ---- 3 the mark
def signs(key): return ak.sign_in(key) is not None
ks.issue("earlier-bot", mark=ks.ORDINARY); time.sleep(0.01)      # a marked key older than NEW: what a lost time of the marks is written again from
NEW = held_key()
check("mark: the issue stores it", ks.entry_for_key(NEW)["mark"] == ks.VM_HELD)
as_key(NEW); put(8, mover=ME, next=f"{ME}: build it")
for extra in ({"mark": "ordinary"}, {"agent_key_mark": "ordinary"}):
    e = call("update", {"item_id": "a8", **extra}); check(f"mark: no call changes it ({sorted(extra)})", e != "" and ks.entry_for_key(NEW)["mark"] == ks.VM_HELD, e)
kept = STORE.read_text()
ks.issue("other-bot", mark=ks.ORDINARY); ks.revoke("other-bot")
check("mark: a rewrite of the store keeps it", ks.entry_for_key(NEW)["mark"] == ks.VM_HELD)
STORE.write_text("{}"); STORE.write_text(kept)
check("mark: a restored store keeps it", signs(NEW) and ak.vm_held(ME))
rewrite(mark=None)
check("mark: a newer key whose mark was dropped is refused", not signs(NEW) and ks.live_entry(ME) is None and ak.vm_held(ME))
(T / "state" / ks.SINCE_FILE).unlink(); ks.issue("other-bot", mark=ks.VM_HELD)
check("mark: with the time of the marks lost, the dropped mark is refused still", not signs(NEW) and ks.mark_of(json.loads(STORE.read_text())["keys"]["other-bot"]) == ks.VM_HELD)
for bad in ("Ordinary", "host", "", 1):
    STORE.write_text(kept); rewrite(mark=bad)
    check(f"mark: {bad!r} is refused", not signs(NEW) and ak.vm_held(ME))
STORE.write_text(kept); (T / "state" / ks.SINCE_FILE).write_text("garbage\n")
rewrite(mark=None, created=1.0)
check("mark: with the time of the marks unreadable, an unmarked key is refused", not signs(NEW))
try:
    ks.issue(ME, mark=ks.ORDINARY); got = "issued"
except ks.StoreError as e:
    got = str(e)
check("mark: and nothing is issued", "no key issued" in got, got)
(T / "state" / ks.SINCE_FILE).unlink()
STORE.write_text("garbage")
check("mark: a store that cannot be read refuses the key and limits the agent", not signs(NEW) and ak.vm_held(ME))
STORE.unlink()
for mark in (None, "", "vm"):
    try:
        ks.issue(ME, mark=mark); got = "issued"
    except ks.StoreError as e:
        got = str(e)
    check(f"mark: an issue with mark {mark!r} is refused", "no key issued" in got and not STORE.exists(), got)

def tool(args, env=None):
    out, err = io.StringIO(), io.StringIO()
    os.environ.update(env or {})
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = agent_keys_tool.main(args)
    finally:
        for k in env or {}: os.environ.pop(k, None)
    return rc, out.getvalue().strip(), err.getvalue()
rc, out, err = tool(["issue", ME]); check("tool: an issue that does not say the kind is refused", rc == 2 and not out and "--mark" in err, (rc, err))
rc, out, err = tool(["issue", ME, "--mark", "ordinary"], {"STACKSHOT_KEY_MARK": "vm-held"}); check("tool: two that differ are refused", rc == 2 and not out, (rc, err))
for args, env, mark in ((["--mark", "vm-held"], None, ks.VM_HELD), ([], {"STACKSHOT_KEY_MARK": "ordinary"}, ks.ORDINARY)):
    rc, out, err = tool(["issue", ME, *args], env)
    check(f"tool: issues {mark} from the {'environment' if env else 'flag'}", rc == 0 and ks.entry_for_key(out)["mark"] == mark, (rc, err))

# ---- the front door's identity of a VM-held key keeps the member and says it is held
AG = ident.agent("main", ME, "1", "pat", True)
check("identity: member and held travel together", ident.agent_member(AG) == "pat" and ident.agent_vm_held(AG) and ident.agent_of(AG) == ("main", ME, "1"), AG)
check("identity: an ordinary member-marked key is not held", not ident.agent_vm_held(ident.agent("main", ME, "1", "pat")) and not ident.agent_vm_held(ident.agent("main", ME, "1")))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
