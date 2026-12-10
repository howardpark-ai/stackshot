"""Scenario test for the page debt of a write on a second board (stackshot/projects/pages.py, `touch` and `nag`): two boards number their items apart, so the same number is two different items.

The machine's own board (`alpha`) and a second board (`beta`, a folder of `[board_create] boards_dir` with a `puller/stackshot.toml`) both hold items 41, 42, 43 and 44, each filed on another project.
The HTTP boundary (`urllib.request.urlopen`) is a fake that answers by address; the hooks are run in this process with the JSON Claude Code would hand them.

Covers:
  * a write with `board` naming the second board, by the direct tool and inside a portal Code Mode script, owes that board's page only, and the reminder (full and repeated) names the item `beta#N`;
  * the same with no `board`, the id itself naming the board; the reply's own id and `project:` line; a create;
  * no `board`, or the own board's name (in `board` or in the id): the own board's page, the item under the own board's name, `alpha#N`;
  * a board the script computes, or one this machine does not hold: no page of the own board is charged;
  * the second board does not answer: the debt waits, naming `beta#N`, and moves to that board's page when it answers;
  * a stored debt that names no board (the older record) still loads, is read as the own board's, and clears; `pending` lists each item with its board;
  * one script that writes on both boards: each call is paired with its own part of the reply, and a call whose part is not in it is asked of its own board;
  * the end-of-turn board check: a write on the second board is no write to the own board's item of that number;
  * the second board never answers: the lookups of one run share one time budget under the hook's limit.

    tests/run-suite touch_boards        -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, time, urllib.error, urllib.parse

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
T = pathlib.Path(_scratch.mkdtemp(prefix="touchboards-"))
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


def I(board, n):
    return f"{board}#{n}"


OWN_URL, BETA_URL = "http://alpha.invalid:8020", "http://beta.invalid:18050"
for d in ("secrets", "touch", "store", "state", "brain", "home", "boards/beta/puller", "boards/beta/secrets"):
    (T / d).mkdir(parents=True)
(T / "secrets/client.token").write_text("own-token-aaaaaaaaaaaa\n")
(T / "boards/beta/secrets/client.token").write_text("beta-token-bbbbbbbbbbbb\n")
(T / "boards/beta/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/beta/secrets"\n[client]\nurl = "{BETA_URL}"\n')
(T / "connectors.json").write_text(json.dumps({
    "servers": {"stackshot": {"connector": "claude.ai Stackshot", "prefix": "mcp__claude_ai_Stackshot__"}},
    "portal": {"connector": "claude.ai Portal", "prefix": "mcp__claude_ai_Portal__"}}))
(T / "stackshot.toml").write_text(
    "[paths]\n" + "".join(f'{k} = "{T}/{v}"\n' for k, v in (("repo", ""), ("secrets", "secrets"), ("project_touch", "touch"), ("store", "store"), ("state", "state"), ("brain", "brain")))
    + f'[server]\nbox = false\n[client]\nurl = "{OWN_URL}"\n[instance]\nboard_url = "https://board.invalid/alpha"\n'
    + f'[board_create]\nboards_dir = "{T}/boards"\n[portal]\ncatalog_file = "{T}/connectors.json"\n')
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
os.environ["HOME"] = str(T / "home")
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

OWN = {"41": "projects/vole", "42": "projects/otter", "43": "projects/heron", "44": "projects/vole"}
BETA = {"41": "projects/newt", "42": "projects/newt", "43": "projects/newt", "44": "projects/newt/sub"}
down: set = set()          # hosts that do not answer
asked: list = []           # (host, read) of every call
hung: set = set()          # hosts that never answer: a call waits its whole timeout
waited = [0.0]             # s those calls waited, added to the clock instead of slept


class _Resp:
    def __init__(self, body): self.status, self._b = 200, body.encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def fake_urlopen(req, timeout=None):
    u = urllib.parse.urlsplit(req.full_url); q = dict(urllib.parse.parse_qsl(u.query)); read = u.path.rsplit("/", 1)[-1]
    asked.append((u.hostname, read))
    if u.hostname in down: raise urllib.error.URLError("down")
    if u.hostname in hung:
        waited[0] += timeout
        raise urllib.error.URLError("timed out")
    if u.hostname == "alpha.invalid" and read == "item-facts":
        return _Resp(json.dumps({"items": {g: {"project": OWN[g[1:]], "status": "open", "mover": "another-pane"} for g in q["ids"].split(",") if g[1:] in OWN}}))
    if u.hostname == "beta.invalid" and read == "item-record":
        n = q["key"].rsplit(chr(35), 1)[-1]
        if n in BETA: return _Resp(json.dumps({"id": "s" + n, "shown": I("beta", n), "record": {"metadata": {"project": BETA[n]}}, "anchors": []}))
    if u.hostname == "alpha.invalid" and read == "page-ts":
        return _Resp(json.dumps({"ts": 1}))          # no page was edited since: every debt stays
    raise urllib.error.HTTPError(req.full_url, 404, "no", {}, io.BytesIO(b"no"))


import urllib.request
urllib.request.urlopen = fake_urlopen
from stackshot.projects import pages

DIRECT, PORTAL = "mcp__claude_ai_Stackshot__", "mcp__claude_ai_Portal__portal_codemode_execute"


def run(cmd, payload):
    old, out = sys.stdin, io.StringIO()
    sys.stdin = io.StringIO(json.dumps(payload))
    try:
        with contextlib.redirect_stdout(out): cmd()
    finally: sys.stdin = old
    return out.getvalue()


def touch(sid, tool, inp, reply="ok"):
    run(pages.cmd_touch, {"session_id": sid, "tool_name": tool, "tool_input": inp, "tool_response": reply})


def direct(sid, args, verb="update", reply="ok"):
    touch(sid, DIRECT + verb, args, reply)


def script(sid, code, reply='"ok"'):
    touch(sid, PORTAL, {"code": "async () => { " + code + " }"}, reply)


def owed(sid):
    return {k: v.get("task") for k, v in pages.load_state(sid).get("touches", {}).items()}


def nag(sid):
    return run(pages.cmd_nag, {"session_id": sid})


# ---- a write on the second board, by `board`
direct("direct", {"board": "beta", "item_id": "41", "next": "ship it"})
check("direct tool, board=beta: only that board's page is owed", owed("direct") == {"projects/newt": I("beta", 41)}, owed("direct"))
said = nag("direct")
check("direct tool: the reminder names the item with its board", I("beta", 41) in said and "projects/newt" in said, said)
check("direct tool: the reminder names neither the own board's page nor board#N", "projects/vole" not in said and I("board", 41) not in said, said)
again = nag("direct")
check("direct tool: the repeated line names the item with its board", f"still owed: projects/newt ({I('beta', 41)}, " in again, again)

script("code", 'return await codemode.stackshot_update({board: "beta", item_id: "43", next: "x"});')
check("Code Mode, board=beta: only that board's page is owed", owed("code") == {"projects/newt": I("beta", 43)}, owed("code"))
said = nag("code")
check("Code Mode: the reminder names beta#N and its page", I("beta", 43) in said and "projects/heron" not in said, said)

for form in (I("board", 42), "#42"):
    sid = "form-" + form[0]
    script(sid, f'await codemode.stackshot_complete({{board: "beta", item_id: "{form}"}});')
    check(f"board=beta with the id written {form}: that board's item", owed(sid) == {"projects/newt": I("beta", 42)}, owed(sid))

script("reply", 'return await codemode.stackshot_update({board: "beta", item_id: "44", next: "x"});',
       reply=f'"updated {I("beta", 44)} [open] project: projects/newt (filed on projects/newt/sub)"')
check("the reply's project line, with board=beta", owed("reply") == {"projects/newt/sub": I("beta", 44)}, owed("reply"))

direct("create", {"board": "beta", "project": "projects/newt", "subject": "s"}, verb="create", reply=f"created {I('beta', 45)} [open]")
check("a create on the second board names the new item with its board", owed("create") == {"projects/newt": I("beta", 45)}, owed("create"))

script("loop", 'for (const id of ids) await codemode.stackshot_complete({board: "beta", item_id: id});', reply=f'"completed {I("board", 41)}"')
check("a computed id: the reply's number is that board's item", owed("loop") == {"projects/newt": I("beta", 41)}, owed("loop"))

# ---- `board` absent
direct("qualified", {"item_id": I("beta", 41), "next": "x"})
check("no board, the id names the second board: its page", owed("qualified") == {"projects/newt": I("beta", 41)}, owed("qualified"))

direct("absent", {"item_id": "41", "next": "x"})
check("no board and a bare number: the own board's page, as before", owed("absent") == {"projects/vole": "g41"}, owed("absent"))
said = nag("absent")
check("...and the reminder names the item with the own board's name", I("alpha", 41) in said and I("beta", 41) not in said, said)
again = nag("absent")
check("...the repeated line too", f"still owed: projects/vole ({I('alpha', 41)}, " in again, again)

direct("own-id", {"item_id": I("alpha", 43), "next": "x"})
check("no board, the id names the own board: that item's page", owed("own-id") == {"projects/heron": "g43"}, owed("own-id"))

# ---- one session, the same number written on both boards
direct("both", {"item_id": "42", "next": "x"})
direct("both", {"board": "beta", "item_id": "42", "next": "x"})
said = nag("both")
check("the same number on both boards: each page is owed for its own board's item", owed("both") == {"projects/otter": "g42", "projects/newt": I("beta", 42)}, owed("both"))
check("...and each is said with its own board's id", f"board item {I('alpha', 42)} changed" in said and f"board item {I('beta', 42)} changed" in said, said)

script("named-own", 'await codemode.stackshot_update({board: "alpha", item_id: "43", next: "x"});')
check("board naming the own board: the own board's page", owed("named-own") == {"projects/heron": "g43"}, owed("named-own"))

# ---- a board that cannot be told or cannot be asked: never the own board's page
asked.clear()
script("computed", 'await codemode.stackshot_update({board: b, item_id: "41", next: "x"});')
check("a board the script computes: nothing is charged from a number alone", owed("computed") == {}, owed("computed"))
check("...and no board is asked about the number", not [a for a in asked if a[1] in ("item-facts", "item-record")], asked)

direct("elsewhere", {"board": "gamma", "item_id": "41", "next": "x"})
check("a board this machine does not hold: no page of another board is charged", "projects/vole" not in owed("elsewhere") and "projects/newt" not in owed("elsewhere"), owed("elsewhere"))
nag("elsewhere")
check("...and the debt that names no page is dropped at the next prompt", owed("elsewhere") == {}, owed("elsewhere"))

down.add("beta.invalid")
direct("down", {"board": "beta", "item_id": "41", "next": "x"})
check("the second board does not answer: the debt waits under no project, naming its board", owed("down") == {pages.NO_PROJECT: I("beta", 41)}, owed("down"))
said = nag("down")
check("...and the reminder names beta#N", I("beta", 41) in said and "projects/vole" not in said, said)
down.clear()
nag("down")
check("when it answers, the debt moves to that board's page", owed("down") == {"projects/newt": I("beta", 41)}, owed("down"))

# ---- a record stored before debts named a board
pages.save_state("old", {"touches": {"projects/vole": {"ts": 1_900_000_000, "task": "g41", "tool": "update"}}})
said = nag("old")
check("an older record loads and is said as the own board's item", I("alpha", 41) in said and "projects/vole" in said, said)
listed = io.StringIO()
with contextlib.redirect_stdout(listed): pages.cmd_pending()
check("pending lists each item with its board", I("alpha", 41) in listed.getvalue() and I("beta", 41) in listed.getvalue(), listed.getvalue())
with contextlib.redirect_stdout(io.StringIO()):
    os.environ["CLAUDE_CODE_SESSION_ID"] = "old"
    pages.cmd_clear("projects/vole")
check("...and clears", owed("old") == {}, owed("old"))

# ---- one script, writes on both boards
def full(board, n, page):
    return f"updated {I(board, n)}.\n{I(board, n)} [open] a subject\nproject: {page}\nnext: x"


OWN42 = 'await codemode.stackshot_update({item_id: "42", next: "x"})'
BETA41 = 'await codemode.stackshot_update({board: "beta", item_id: "41", next: "x"})'
want = {"projects/otter": "g42", "projects/newt": I("beta", 41)}
a, b = full("alpha", 42, "projects/otter"), full("beta", 41, "projects/newt")
script("two", f"return [{OWN42}, {BETA41}];", reply=json.dumps([a, b]))
check("one script, both boards: each item is paired with its own board's page", owed("two") == want, owed("two"))
script("two-rev", f"return [{BETA41}, {OWN42}];", reply=json.dumps([b, a]))
check("...the other board's write first, the same", owed("two-rev") == want, owed("two-rev"))
script("two-joined", f"return [{OWN42}, {BETA41}].join();", reply=json.dumps(a + "\n" + b))
check("...both replies joined into one string, the same", owed("two-joined") == want, owed("two-joined"))
script("two-wrapped", f"return [{OWN42}, {BETA41}];", reply=[{"type": "text", "text": json.dumps([a, b])}])
check("...inside the portal's own wrapper, the same", owed("two-wrapped") == want, owed("two-wrapped"))
script("two-own", f"{BETA41}; return {OWN42};", reply=json.dumps(a))
check("only the own board's reply returned: the other item's page is read from its board", owed("two-own") == want, owed("two-own"))
script("two-beta", f"{OWN42}; return {BETA41};", reply=json.dumps(b))
check("only the other board's reply returned: the own item's page is read from the own board", owed("two-beta") == want, owed("two-beta"))
script("two-loop", f'{OWN42}; for (const id of ids) await codemode.stackshot_update({{board: "beta", item_id: id, next: "x"}});', reply=json.dumps([a, b]))
check("a computed id beside an own-board write: it is the number in that board's own reply", owed("two-loop") == want, owed("two-loop"))


# ---- the end-of-turn board check: which items the turn wrote to
def turn(name, code):
    tp = T / f"{name}.jsonl"
    recs = [{"type": "user", "timestamp": "2030-01-01T00:00:00Z", "message": {"content": "go"}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": PORTAL, "input": {"code": "async () => { " + code + " }"}}]}}]
    tp.write_text("".join(json.dumps(r) + "\n" for r in recs))
    return pages.turn_activity(str(tp))


line = f"Board:\n- {I('board', 41)}: no change, it was not touched"
for n, (label, args) in enumerate((("board=beta", f'board: "beta", item_id: "{I("board", 41)}"'), ("an id naming beta", f'item_id: "{I("beta", 41)}"'),
                                   ("a computed board", f'board: b, item_id: "{I("board", 41)}"'))):
    act = turn(f"turn{n}", "await codemode.stackshot_update({" + args + ', sender: "me", next: "x"});')
    check(f"{label}: the write counts as work but names no item of the own board", act["writes"] and "g41" not in act["items"], act)
    noted = pages.board_foreign("t", line, act)
    check(f"{label}: a Board line on the own board's item of that number is still noted as another session's", [g for g, _ in noted] == ["g41"], noted)
act = turn("turn-own", f'await codemode.stackshot_update({{board: "alpha", item_id: "{I("board", 41)}", sender: "me", next: "x"}});')
check("a write naming the own board is that item's", act["items"] == {"g41": True} and pages.board_foreign("t", line, act) == [], act)

# ---- the second board never answers: one time budget for the whole run
real_clock = time.monotonic
time.monotonic = lambda: real_clock() + waited[0]
hung.add("beta.invalid")
try:
    began = time.monotonic()
    script("hung", "".join(f'await codemode.stackshot_update({{board: "beta", item_id: "{n}", next: "x"}}); ' for n in (41, 42, 43, 44)))
    took = time.monotonic() - began
finally:
    time.monotonic = real_clock; hung.clear()
check("four writes against a board that never answers end inside the hook's time limit", took < pages.HOOK_SECONDS - 1, took)
check("...and the debt waits under no project, naming that board", list(owed("hung")) == [pages.NO_PROJECT] and str(owed("hung")[pages.NO_PROJECT]).startswith(I("beta", "")), owed("hung"))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
