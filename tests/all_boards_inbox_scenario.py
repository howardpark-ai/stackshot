"""Scenario test for `--board all` on the client's inbox calls (stackshot/fleet/client.py): a line that waits on ANY board of the machine is found, and a hold or a release reaches every board.

The machine keeps its own board (`alpha`) and two others made in a scratch folder (`beta`, `gamma`: each a folder of `[board_create] boards_dir` with a `puller/stackshot.toml`, its own address and its own client token);
a fourth (`zeta`) is made later in the test, with no change to any code. The HTTP boundary (`urllib.request.urlopen`) is a fake that answers by address; nothing is called over a network and no live
board, token or config is read.

Covers:
  * no `--board`: the own board only, as before (a line on another board is not seen: that is the gap `all` closes);
  * `get inbox-waiting --board all`: a line queued only on the LAST board is reported waiting; a line only on a board registered afterwards is found with no code change; hub and msg add up; `boards` has each answer;
  * `get inbox-holds --board all`: the union of the holds, each row with its board;
  * a board that cannot be reached (down, a refusal, no token) is no answer, never "nothing waits": with another board's answer the merged answer names it in `unreachable` and `note`; with no answer at all the
    call fails as the single-board call fails ([status] text, exit 1); a board that is down while a line waits on another does not hide that line;
  * `post inbox-hold` and `post inbox-release --board all` reach every board with that board's token, print each board's outcome, and exit 1 when any board refused or was not reached;
  * `post agent-state` (the fleet's snapshot the audit reads): no flag or `--board all` posts the same file to every board, `--board <name>` to that board only, a board that does not answer is named and fails the call;
  * `--board all` on any other call is refused; `drain` drains the own board as ever and another board only when a line waits there (the session is never registered on a board it was not on), confirms each board's lines to that board, names a board that does not answer, and stops within its time cap.

    tests/run-suite all_boards_inbox        -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, time, urllib.error, urllib.parse

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="allboardsinbox-"); T = pathlib.Path(tmp)       # locked while it runs, removed when the run ends (pass or fail)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


URL = {"alpha": "http://alpha.invalid:8020", "beta": "http://beta.invalid:1", "gamma": "http://gamma.invalid:1", "zeta": "http://zeta.invalid:1", "omega": "http://omega.invalid:1"}
TOK = {n: f"{n}-token-0123456789abcdef" for n in URL}
HOST = {urllib.parse.urlsplit(u).hostname: n for n, u in URL.items()}
(T / "main-secrets").mkdir(); (T / "main-secrets/client.token").write_text(TOK["alpha"] + "\n")
(T / "stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/main-secrets"\n[client]\nurl = "{URL["alpha"]}"\n[instance]\nboard_url = "https://board.invalid/alpha"\n[board_create]\nboards_dir = "{T}/boards"\n')
(T / "registry").mkdir()


def make_board(name, token=True):
    (T / f"boards/{name}/puller").mkdir(parents=True); (T / f"boards/{name}/secrets").mkdir()
    (T / f"boards/{name}/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/{name}/secrets"\n[client]\nurl = "{URL[name]}"\n')
    if token: (T / f"boards/{name}/secrets/client.token").write_text(TOK[name] + "\n")


make_board("beta"); make_board("gamma")
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_CLI_REGISTRY=str(T / "registry"))
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

from stackshot.fleet import client

WAIT: dict[str, dict[str, dict]] = {n: {} for n in URL}      # board -> key -> {"hub": n, "msg": n}
HOLDS: dict[str, list] = {n: [] for n in URL}                  # board -> rows of inbox-holds
DOWN: set[str] = set()                                         # boards whose address does not answer
REFUSE: set[str] = set()                                       # boards that answer every post with a 400
DRAIN: dict[str, list] = {n: [] for n in URL}                  # board -> deliveries its drain hands out
REGISTERED: set[str] = set()                                   # boards whose drain was called: the real server registers a session it does not know there
FAILDRAIN: set[str] = set()                                    # boards whose drain call answers 500
NOTIME: set[str] = set()                                       # boards whose inbox-waiting answer takes the rest of the budget
SLOW: dict[str, float] = {n: 0.0 for n in URL}                 # board -> seconds its answer takes (cut at the call's timeout, as a socket's would be)
calls: list[dict] = []
printed: list[str] = []


class _Resp:
    def __init__(self, status, body): self.status, self._b = status, body.encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def fake_urlopen(req, timeout=0):
    u = urllib.parse.urlsplit(req.full_url); q = urllib.parse.parse_qs(u.query)
    hdr = {k.lower(): v for k, v in req.header_items()}
    body = json.loads(req.data) if req.data else None
    board = HOST[u.hostname]
    calls.append({"board": board, "path": u.path, "auth": hdr.get("authorization", ""), "body": body, "timeout": timeout})
    if SLOW[board]:
        import time as _t; _t.sleep(min(SLOW[board], timeout or SLOW[board]))
        if SLOW[board] > (timeout or 1e9): raise urllib.error.URLError("timed out")
    if board in DOWN: raise urllib.error.URLError("connection refused")
    if body is not None and board in REFUSE: raise urllib.error.HTTPError(req.full_url, 400, "x", {}, io.BytesIO(json.dumps({"error": "refused here"}).encode()))
    if u.path == "/client/inbox-waiting" and board in NOTIME: time.sleep(client.DRAIN_BUDGET)
    if u.path == "/client/inbox-waiting":
        keys = [k for k in (q.get("key") or [""])[0].split(",") if k]
        if not keys: raise urllib.error.HTTPError(req.full_url, 400, "x", {}, io.BytesIO(b"key = the session's name"))
        n = {"hub": 0, "msg": 0}
        for k in keys:
            for s in n: n[s] += WAIT[board].get(k, {}).get(s, 0)
        return _Resp(200, json.dumps({"keys": keys, **n, "waiting": any(n.values()), "held": {"hub": False, "msg": any(r["key"] in keys for r in HOLDS[board])}}))
    if u.path == "/client/inbox-holds":
        key = (q.get("key") or [""])[0]
        return _Resp(200, json.dumps({"holds": [r for r in HOLDS[board] if not key or r["key"] == key], "now": 1000 + len(board)}))
    if u.path == "/client/inbox-hold": return _Resp(200, json.dumps({"held": {"msg": body["keys"], "hub": body["keys"]}, "expires": 2000}))
    if u.path == "/client/inbox-release": return _Resp(200, json.dumps({"released": {"msg": body["keys"], "hub": []}}))
    if u.path == "/client/drain" and board in FAILDRAIN: raise urllib.error.HTTPError(req.full_url, 500, "x", {}, io.BytesIO(b"server error"))
    if u.path == "/client/drain":
        REGISTERED.add(board)
        return _Resp(200, json.dumps({"deliveries": DRAIN[board]}))
    if u.path == "/client/ack": return _Resp(200, "{}")
    return _Resp(200, "{}")


client.urllib.request.urlopen = fake_urlopen


def run(*argv, stdin=""):
    """(exit code, stdout, stderr, the calls made)."""
    calls.clear(); out, err = io.StringIO(), io.StringIO(); old = sys.stdin; sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *argv])
    finally: sys.stdin = old
    printed.append(out.getvalue() + err.getvalue())
    return rc, out.getvalue(), err.getvalue(), list(calls)


def js(out):
    try: return json.loads(out)
    except Exception: return None


SESSION = "site-builder"

# ---- today's behavior with no flag: the own board only
WAIT["gamma"][SESSION] = {"msg": 1}          # a line only on the LAST board
rc, out, err, c = run("get", "inbox-waiting", SESSION)
d = js(out)
check("no --board: the own board only, and the line on gamma is not seen", rc == 0 and d and d["waiting"] is False and [x["board"] for x in c] == ["alpha"], (rc, out, c))

# ---- --board all finds it
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
d = js(out)
check("all: a line only on the last board is waiting", rc == 0 and d and d["waiting"] is True and d["msg"] == 1 and d["hub"] == 0, (rc, out, err))
check("all: every board was asked once, the own board first, each with its own token", [(x["board"], x["auth"]) for x in c] == [(n, "Bearer " + TOK[n]) for n in ("alpha", "beta", "gamma")], c)
check("all: boards carries each answer", d and set(d["boards"]) == {"alpha", "beta", "gamma"} and d["boards"]["gamma"]["waiting"] is True and d["boards"]["alpha"]["waiting"] is False, d)
check("all: nothing unreachable is said when every board answered", d and "unreachable" not in d and "note" not in d, d)
rc, out, err, c = run("--board", "all", "get", "inbox-waiting", SESSION + ",00000000-0000-4000-8000-000000000000")
check("the flag may stand anywhere on the line, and the keys are sent as given", rc == 0 and js(out)["waiting"] is True and c[0]["auth"] == "Bearer " + TOK["alpha"], (rc, out))

WAIT["gamma"].clear(); WAIT["alpha"][SESSION] = {"hub": 2}; WAIT["beta"][SESSION] = {"msg": 3}
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
d = js(out)
check("all: hub and msg add up across boards", d and d["hub"] == 2 and d["msg"] == 3 and d["waiting"] is True, d)
WAIT["alpha"].clear(); WAIT["beta"].clear()
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
check("all: nothing waiting anywhere is false, exit 0", rc == 0 and js(out)["waiting"] is False, (rc, out))

# ---- a board registered later is found with no code change
make_board("zeta"); WAIT["zeta"][SESSION] = {"msg": 1}
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
d = js(out)
check("a board made later, with a line only there, is found", rc == 0 and d["waiting"] is True and "zeta" in d["boards"] and [x["board"] for x in c][-1] == "zeta", (rc, out))
WAIT["zeta"].clear()

# ---- unreachable is no answer, never nothing
WAIT["gamma"][SESSION] = {"msg": 1}; DOWN.add("beta")
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
d = js(out)
check("a board that is down does not hide a line waiting on another", rc == 0 and d["waiting"] is True, (rc, out))
check("the down board is named in unreachable and note", d and d.get("unreachable") == ["beta"] and "beta" in d.get("note", "") and "not nothing" in d["note"], d)
WAIT["gamma"].clear()
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
d = js(out)
check("a down board with nothing waiting elsewhere: the answer says it is unknown", rc == 0 and d["waiting"] is False and d["unreachable"] == ["beta"], (rc, out))
DOWN.update({"alpha", "gamma", "zeta"})
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
rc1, out1, err1, c1 = run("get", "inbox-waiting", SESSION)
check("no board answered: the failure of the single-board call, exit 1, no JSON answer", rc == 1 and js(out) is None and out.startswith("[0] ") and (rc, out) == (rc1, out1), (rc, out, rc1, out1))
DOWN.clear()
(T / "boards/gamma/secrets/client.token").unlink()
rc, out, err, c = run("get", "inbox-waiting", SESSION, "--board", "all")
d = js(out)
check("a board with no token on this machine is no answer, named, and the others are still asked", rc == 0 and d and "gamma" in d["unreachable"] and "gamma" not in d["boards"] and {"alpha", "beta", "zeta"} <= set(d["boards"]), (rc, out))
(T / "boards/gamma/secrets/client.token").write_text(TOK["gamma"] + "\n")
rc, out, err, c = run("get", "inbox-waiting", "--board", "all")
check("a refusal of every board (no key) fails like the single call", rc == 1 and out.startswith("[400]"), (rc, out))

# ---- holds: the union, each row tagged
HOLDS["alpha"] = [{"kind": "msg", "key": SESSION, "origin": "api", "since": 1, "expires": 9}]
HOLDS["zeta"] = [{"kind": "hub", "key": SESSION, "origin": "file", "since": None, "expires": None}, {"kind": "hub", "key": "other", "origin": "api", "since": 1, "expires": 9}]
rc, out, err, c = run("get", "inbox-holds", "--board", "all")
d = js(out)
check("holds: the union of every board's rows, each with its board", rc == 0 and d and sorted((r["board"], r["key"]) for r in d["holds"]) == [("alpha", SESSION), ("zeta", "other"), ("zeta", SESSION)] and "unreachable" not in d, (rc, out))
rc, out, err, c = run("get", "inbox-holds", SESSION, "--board", "all")
check("holds with a key: that key's rows of every board", rc == 0 and sorted(r["board"] for r in js(out)["holds"]) == ["alpha", "zeta"], (rc, out))
DOWN.add("zeta")
rc, out, err, c = run("get", "inbox-holds", "--board", "all")
d = js(out)
check("holds: a down board is named, its holds are unknown, not none", rc == 0 and d["unreachable"] == ["zeta"] and "note" in d and all(r["board"] != "zeta" for r in d["holds"]), (rc, out))
DOWN.update({"alpha", "beta", "gamma"})
rc, out, err, c = run("get", "inbox-holds", "--board", "all")
check("holds: no board answered is the single call's failure", rc == 1 and out.startswith("[0] "), (rc, out))
DOWN.clear()
rc, out, err, c = run("get", "inbox-holds")
check("holds with no flag: the own board only", rc == 0 and [x["board"] for x in c] == ["alpha"] and "board" not in js(out)["holds"][0], (rc, out, c))

# ---- hold and release reach every board
rc, out, err, c = run("post", "inbox-hold", SESSION, "tid-1", "--minutes", "5", "--board", "all")
d = js(out)
check("hold: posted to every board with its own token and the same body", rc == 0 and d and d["ok"] is True and sorted(d["boards"]) == ["alpha", "beta", "gamma", "zeta"]
      and sorted((x["board"], x["auth"]) for x in c) == sorted((n, "Bearer " + TOK[n]) for n in ("alpha", "beta", "gamma", "zeta"))
      and all(x["body"] == {"keys": [SESSION, "tid-1"], "minutes": "5"} for x in c), (rc, out, c))
check("hold: each board's outcome is listed", all(v["status"] == 200 and "result" in v for v in d["boards"].values()), d)
REFUSE.add("beta")
rc, out, err, c = run("post", "inbox-hold", SESSION, "--board", "all")
d = js(out)
check("hold: a board that refused makes exit 1, the others are still posted, the outcome names it", rc == 1 and d["ok"] is False and d["boards"]["beta"]["status"] == 400 and "refused here" in d["boards"]["beta"]["error"]
      and d["boards"]["gamma"]["status"] == 200 and len(c) == 4 and "beta" in err, (rc, out, err))
REFUSE.clear(); DOWN.add("gamma")
rc, out, err, c = run("post", "inbox-release", SESSION, "--kind", "msg", "--board", "all")
d = js(out)
check("release: a board not reached makes exit 1 (the caller keeps its ledger row), the rest are released", rc == 1 and d["ok"] is False and d["boards"]["gamma"]["status"] == 0
      and d["boards"]["alpha"]["status"] == 200 and d["boards"]["zeta"]["status"] == 200 and all(x["body"] == {"keys": [SESSION], "kinds": ["msg"]} for x in c), (rc, out, err))
DOWN.clear()
rc, out, err, c = run("post", "inbox-release", SESSION, "--board", "all")
check("release: every board took it, exit 0", rc == 0 and js(out)["ok"] is True and len(c) == 4, (rc, out))
rc, out, err, c = run("post", "inbox-hold", SESSION)
check("hold with no flag: the own board only, the server's JSON as before", rc == 0 and [x["board"] for x in c] == ["alpha"] and "held" in js(out) and "boards" not in js(out), (rc, out, c))
rc, out, err, c = run("post", "inbox-hold", "--board", "all")
check("hold with no key is still the usage, with no call", rc == 1 and "usage" in err and not c, (rc, err, c))

# ---- the flag is for these four calls only
for argv in (("get", "items", "x"), ("post", "ack"), ("message", "a", "b", "--sender", "c")):
    rc, out, err, c = run(*argv, "--board", "all")
    check(f"--board all is refused for `{' '.join(argv)}`, with no call", rc == 1 and "--board all is for" in err and not c, (rc, err, c))
rc, out, err, c = run("drain", "--board", "all")
check("--board all on a hook verb is refused", rc == 1 and not c, (rc, err))

# ---- drain: the own board as ever; another board only when a line waits there for the session (so it never registers the session on a board it was not on)
SID = "11111111-2222-4333-8444-555555555555"
for n in URL: DOWN.discard(n)
REGISTERED.clear(); WAIT["gamma"][SID] = {"msg": 2}      # a line waits on gamma only; beta and zeta have none and do not know the session
DRAIN["alpha"] = [{"text": "line on alpha", "ids": ["a1"]}]; DRAIN["gamma"] = [{"text": "line on gamma", "ids": ["g1", "g2"]}]; DRAIN["beta"] = [{"text": "must not be read", "ids": ["b1"]}]
rc, out, err, c = run("drain", stdin=json.dumps({"session_id": SID}))
drains = [x["board"] for x in c if x["path"] == "/client/drain"]
check("drain: the own board and the board with a waiting line are drained, in that order; no other", rc == 0 and drains == ["alpha", "gamma"] and out.split("\n")[:2] == ["line on alpha", "line on gamma"], (rc, out, drains))
check("drain: a board where nothing waits is only read (inbox-waiting), never drained: the session is not registered there", REGISTERED == {"alpha", "gamma"} and "beta" not in REGISTERED and "zeta" not in REGISTERED
      and sorted(x["board"] for x in c if x["path"] == "/client/inbox-waiting") == ["beta", "gamma", "zeta"], (REGISTERED, [(x["board"], x["path"]) for x in c]))
acks = {x["board"]: x["body"]["delivered"] for x in c if x["path"] == "/client/ack"}
check("drain: each board's lines are confirmed to the board they came from, on that board only", acks == {"alpha": ["a1"], "gamma": ["g1", "g2"]}, acks)
check("drain: a board's call carries that board's token", all(x["auth"] == "Bearer " + TOK[x["board"]] for x in c), c)
check("drain: every board answered, so no 'no answer' line", "no answer" not in out, out)
WAIT["gamma"].clear()
REGISTERED.clear(); DRAIN["alpha"] = []
rc, out, err, c = run("drain", stdin=json.dumps({"session_id": SID}))
check("drain: nothing waits on any other board: only the own board is drained, and nothing is registered elsewhere", rc == 0 and REGISTERED == {"alpha"} and out == "", (rc, out, REGISTERED))
DOWN.add("beta"); WAIT["gamma"][SID] = {"msg": 1}; DRAIN["gamma"] = [{"text": "line on gamma", "ids": ["g1"]}]; REGISTERED.clear()
rc, out, err, c = run("drain", stdin=json.dumps({"session_id": SID}))
check("drain: a board that does not answer is named, never read as nothing waiting, and the others are still drained", rc == 0 and "line on gamma" in out and "no answer from the board beta" in out and "gamma" not in out.split("no answer")[1] and "beta" not in REGISTERED, (rc, out))
DOWN.clear(); WAIT["gamma"].clear(); DRAIN.update({n: [] for n in URL})

# ---- a board that says a line waits but is not drained is named, not forgotten
WAIT["gamma"][SID] = {"msg": 1}; DRAIN["gamma"] = [{"text": "line on gamma", "ids": ["g1"]}]
FAILDRAIN.add("gamma")
rc, out, err, c = run("drain", stdin=json.dumps({"session_id": SID}))
check("drain: a board that says a line waits and whose drain call fails is named", rc == 0 and "no answer from the board gamma" in out and "beta" not in out and "line on gamma" not in out, (rc, out))
FAILDRAIN.clear()
client.DRAIN_BUDGET = 1.0
NOTIME.add("gamma")        # the fake spends the budget while it answers gamma's inbox-waiting: a line waits there and no time is left to drain it
rc, out, err, c = run("drain", stdin=json.dumps({"session_id": SID}))
check("drain: a board that says a line waits but the budget is gone is named, and not drained", rc == 0 and "no answer from the board" in out and "gamma" in out and "/client/drain" not in [x["path"] for x in c if x["board"] == "gamma"], (rc, out, [(x["board"], x["path"]) for x in c]))
NOTIME.clear(); client.DRAIN_BUDGET = 8.0; WAIT["gamma"].clear(); DRAIN.update({n: [] for n in URL})

# ---- the 8 seconds are a real cap: a slow board cannot hold the hook past it (the budget is made short here)
client.DRAIN_BUDGET = 1.0
for n in URL: SLOW[n] = 10.0
WAIT["gamma"][SID] = {"msg": 1}
t0 = time.monotonic(); rc, out, err, c = run("drain", stdin=json.dumps({"session_id": SID})); took = time.monotonic() - t0
check("drain: with every board slow it returns within the budget plus a small margin", rc == 0 and took < 1.0 + 1.0, took)
check("drain: no call was given more than the time left", all(x["timeout"] <= 1.0 + 0.01 for x in c), [(x["board"], x["timeout"]) for x in c])
check("drain: the boards not reached in time are named", "no answer from the board" in out and "beta" in out and "zeta" in out, out)
for n in URL: SLOW[n] = 0.0
client.DRAIN_BUDGET = 8.0; WAIT["gamma"].clear()

# ---- the agent-state snapshot (the fleet's busy/idle list the audit reads) reaches every board, not the own one only
DOWN.clear(); REFUSE.clear()
SNAP = T / "agent-state.json"; SNAP.write_text('{"schema": 1, "written": 5, "agents": {"site-builder": {"state": "busy"}}}')
posts = lambda c: [(x["board"], x["auth"]) for x in c if x["path"] == "/client/agent-state"]
rc, out, err, c = run("post", "agent-state", "--file", str(SNAP))
d = js(out)
check("agent-state, no flag: the snapshot goes to every board of the machine, each with its own token", rc == 0 and posts(c) == [(n, "Bearer " + TOK[n]) for n in ("alpha", "beta", "gamma", "zeta")], (rc, out, err, posts(c)))
check("agent-state, no flag: every board got the same body", all(x["body"] == {"schema": 1, "written": 5, "agents": {"site-builder": {"state": "busy"}}} for x in c if x["path"] == "/client/agent-state"), c)
check("agent-state, no flag: the answer names each board", d and d["ok"] is True and set(d["boards"]) == {"alpha", "beta", "gamma", "zeta"}, out)
rc, out, err, c = run("post", "agent-state", "--file", str(SNAP), "--board", "all")
check("agent-state --board all: the same", rc == 0 and [b for b, _a in posts(c)] == ["alpha", "beta", "gamma", "zeta"], (rc, out, err))
rc, out, err, c = run("post", "agent-state", "--file", str(SNAP), "--board", "beta")
check("agent-state --board <name>: that board only, as before", rc == 0 and posts(c) == [("beta", "Bearer " + TOK["beta"])], (rc, out, err, posts(c)))
DOWN.add("beta"); REFUSE.add("gamma")
rc, out, err, c = run("post", "agent-state", "--file", str(SNAP))
d = js(out)
check("agent-state: a board that is down or refuses does not stop the others, is named, and the call fails", rc == 1 and [b for b, _a in posts(c)] == ["alpha", "beta", "gamma", "zeta"] and d and d["ok"] is False
      and d["boards"]["alpha"]["status"] == 200 and d["boards"]["zeta"]["status"] == 200 and d["boards"]["beta"]["status"] == 0 and d["boards"]["gamma"]["status"] == 400 and "beta" in err and "gamma" in err, (rc, out, err))
DOWN.clear(); REFUSE.clear()

# ---- no secret printed
check("no token appears in anything a command printed", all(t not in "".join(printed) for t in TOK.values()), None)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
