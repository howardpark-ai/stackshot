"""Scenario test for the client calls beside the inbox ones that must also see every board of the machine (stackshot/fleet/client.py): `get holds --board all`, and the `held` post the UserPromptSubmit hook makes (with the
confirmation of what it printed, to the board each line came from).

The machine keeps its own board (`alpha`) and two others made in a scratch folder (`beta`, `gamma`), each with its own address and client token. The HTTP boundary (`urllib.request.urlopen`) is a fake that answers by
address; nothing is called over a network and no live board, token or config is read.

Covers:
  * `get holds` and `holds` with no flag: the own board only, as before; with `--board all`: the item parked on the LAST board is listed, each board's report under a `board <name>:` line;
  * a board that gives no answer is named, never read as nothing parked; with no answer at all the call fails as a single read does (exit 1);
  * `--board all` is still refused on a call outside the list;
  * the hook's held notices: a notice held on the LAST board is printed, and acknowledged to that board only, with that board's token, after it was printed; a board that is down does not hide another board's notice;
    the calls share the budget.

    tests/run-suite all_boards_holds_held        -> exit 0 / 1"""
import contextlib, http.client, io, json, os, pathlib, sys, time, urllib.error, urllib.parse, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="allboardsheld-"); T = pathlib.Path(tmp)       # locked while it runs, removed when the run ends (pass or fail)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


URL = {"alpha": "http://alpha.invalid:8020", "beta": "http://beta.invalid:1", "gamma": "http://gamma.invalid:1"}
TOK = {n: f"{n}-token-0123456789abcdef" for n in URL}
HOST = {urllib.parse.urlsplit(u).hostname: n for n, u in URL.items()}
(T / "main-secrets").mkdir(); (T / "main-secrets/client.token").write_text(TOK["alpha"] + "\n")
(T / "stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/main-secrets"\n[client]\nurl = "{URL["alpha"]}"\n[instance]\nboard_url = "https://board.invalid/alpha"\n[board_create]\nboards_dir = "{T}/boards"\n')
(T / "registry").mkdir()


def make_board(name):
    (T / f"boards/{name}/puller").mkdir(parents=True); (T / f"boards/{name}/secrets").mkdir()
    (T / f"boards/{name}/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/{name}/secrets"\n[client]\nurl = "{URL[name]}"\n')
    (T / f"boards/{name}/secrets/client.token").write_text(TOK[name] + "\n")


make_board("beta"); make_board("gamma")
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_CLI_REGISTRY=str(T / "registry"))
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

from stackshot.fleet import client

HOLDS = {n: "no open item is parked without something holding it\n" for n in URL}      # board -> what its `holds` read says
HELD: dict[str, list[str]] = {n: [] for n in URL}                                       # board -> the notice lines held for the session
DOWN: set[str] = set()
SLOW: dict[str, float] = {n: 0.0 for n in URL}     # board -> seconds its answer takes (cut at the call's timeout, as a socket's would be)
FAILACK: set[str] = set()                           # boards whose ack answers 500
calls: list[dict] = []
GATE: list[threading.Barrier] = []     # set: every read waits until all boards have been asked; a read asked only after another one answered fails
REFUSES: set[str] = set()              # boards that answer 404
SID = "0123abcd-0123-4abc-8abc-0123456789ab"


class _Resp:
    def __init__(self, status, body): self.status, self._b = status, body.encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


CUT: dict[str, Exception] = {}       # board -> what reading the body of its 502 raises


class _CutBody(io.BytesIO):
    def __init__(self, why): super().__init__(); self.why = why
    def read(self, *a): raise self.why


def fake_urlopen(req, timeout=0):
    u = urllib.parse.urlsplit(req.full_url)
    hdr = {k.lower(): v for k, v in req.header_items()}
    body = json.loads(req.data) if req.data else None
    board = HOST[u.hostname]
    calls.append({"board": board, "path": u.path, "auth": hdr.get("authorization", ""), "body": body, "timeout": timeout})
    if SLOW[board]:
        time.sleep(min(SLOW[board], timeout or SLOW[board]))
        if SLOW[board] > (timeout or 1e9): raise urllib.error.URLError("timed out")
    if board in DOWN: raise urllib.error.URLError("connection refused")
    if board in CUT: raise urllib.error.HTTPError(req.full_url, 502, "x", {}, _CutBody(CUT[board]))
    if board in REFUSES: raise urllib.error.HTTPError(req.full_url, 404, "x", {}, io.BytesIO(b"no such thing"))
    if GATE:
        try: GATE[0].wait()
        except threading.BrokenBarrierError as e: raise urllib.error.URLError("the boards were asked one after another") from e
    if u.path in ("/client/inbox-waiting", "/client/inbox-holds", "/client/open-records"): return _Resp(200, json.dumps({"keys": [], "holds": [], "items": [], "now": 1}))
    if body and "ack" in body and board in FAILACK: raise urllib.error.HTTPError(req.full_url, 500, "x", {}, io.BytesIO(b"server error"))
    if u.path == "/client/holds": return _Resp(200, HOLDS[board])
    if u.path == "/client/held":
        if body and "ack" in body:
            removed = [i for i in body["ack"] if i in HELD[board]]
            HELD[board] = [i for i in HELD[board] if i not in removed]
            return _Resp(200, json.dumps({"removed": len(removed)}))
        return _Resp(200, json.dumps({"text": "\n".join(f"[notice {i}]" for i in HELD[board]), "ids": list(HELD[board])}))
    return _Resp(200, "{}")


client.urllib.request.urlopen = fake_urlopen


def run(*argv):
    calls.clear(); out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *argv])
    return rc, out.getvalue(), err.getvalue(), list(calls)


# ---- get holds
HOLDS["gamma"] = "1 open item(s) parked that nothing holds now\ngamma#7 · mover none · wake none · set by unknown (before the record) · a subject\n"
for form in (("get", "holds"), ("holds",)):
    rc, out, err, c = run(*form)
    check(f"{' '.join(form)}, no flag: the own board only, as before", rc == 0 and [x["board"] for x in c] == ["alpha"] and "gamma#7" not in out, (rc, out, c))
    rc, out, err, c = run(*form, "--board", "all")
    check(f"{' '.join(form)} --board all: the item parked only on the last board is listed", rc == 0 and "gamma#7" in out, (rc, out, err))
    check(f"{' '.join(form)} --board all: every board asked once, each with its own token", sorted((x["board"], x["auth"]) for x in c) == [(n, "Bearer " + TOK[n]) for n in ("alpha", "beta", "gamma")], c)
    check(f"{' '.join(form)} --board all: each board's report stands under a line naming the board", all(f"board {n}:" in out for n in URL), out)
    check(f"{' '.join(form)} --board all: this machine's own board is listed first", out.startswith("board alpha:\n"), out)
rc, out, err, c = run("get", "holds", "--board", "beta")
check("get holds --board <name>: that board only", rc == 0 and [x["board"] for x in c] == ["beta"], (rc, out, c))

DOWN.add("beta")
rc, out, err, c = run("get", "holds", "--board", "all")
check("all: a board that is down is named, never read as nothing parked, and does not hide another board's item", rc == 0 and "gamma#7" in out and "no answer from beta" in out and "not nothing" in out, (rc, out))
DOWN.update(URL)
rc, out, err, c = run("get", "holds", "--board", "all")
check("all: no board answered: the failure of a single read, exit 1", rc == 1 and out.startswith("["), (rc, out))
DOWN.clear()
REFUSES.add("beta")
rc, out, err, c = run("get", "holds", "--board", "all")
check("all: a refusal's hint names the board that refused", rc == 0 and "this call went to the board beta;" in out, (rc, out))
REFUSES.clear()
for what, *key in (("holds",), ("inbox-holds",), ("inbox-waiting", "site-builder"), ("open-records", "site-builder")):
    GATE[:] = [threading.Barrier(len(URL), timeout=5)]
    rc, out, err, c = run("get", what, *key, "--board", "all")
    check(f"get {what} --board all asks the boards side by side", rc == 0 and len(c) == len(URL) and "asked one after another" not in out, (rc, out, err))
GATE.clear()
# ---- an error answer whose body is cut off or stalls: that board is unanswered, the others' answers stay
for how, why in (("cut off", http.client.IncompleteRead(b"par", 10)), ("stalled", TimeoutError("timed out"))):
    CUT["beta"] = why
    for what, *key in (("holds",), ("inbox-holds",), ("inbox-waiting", "site-builder"), ("open-records", "site-builder")):
        try: rc, out, err, c = run("get", what, *key, "--board", "all")
        except Exception as e: rc, out, err, c = None, f"raised {type(e).__name__}", "", []
        named = "no answer from beta ([502] " in out and type(why).__name__ in out
        kept = what == "holds" and "board gamma:" in out or what != "holds" and '"unreachable": ["beta"]' in out
        check(f"get {what} --board all: a 502 with a body {how} loses that board's answer only", rc == (1 if what == "open-records" else 0) and named and kept, (rc, out, err))
    try: rc, out, err, c = run("get", "holds", "--board", "beta")
    except Exception as e: rc, out, err, c = None, f"raised {type(e).__name__}", "", []
    check(f"get holds, one board: a 502 with a body {how} is a failure line, not a crash", rc == 1 and out.startswith("[502] ") and type(why).__name__ in out, (rc, out, err))
CUT.clear()
rc, out, err, c = run("get", "state-files", "--board", "all")
check("--board all on a call outside the list is still refused", rc == 1 and "is for:" in err and "get holds" in err, (rc, err))

# ---- the held post (the hook): every board, each line acknowledged to its own board
shown: list[str] = []
HELD["gamma"] = ["g1", "g2"]
calls.clear(); client.held_all(SID, "site-builder", shown.append)
check("held: a notice held only on the last board is printed", shown == ["[notice g1]\n[notice g2]"], shown)
check("held: it is acknowledged to that board only, with that board's token, after it was fetched",
      [(x["board"], "ack" in (x["body"] or {})) for x in calls] == [("alpha", False), ("beta", False), ("gamma", False), ("gamma", True)]
      and calls[-1]["auth"] == "Bearer " + TOK["gamma"] and calls[-1]["body"]["ack"] == ["g1", "g2"], calls)
check("held: the lines are gone from that board after the ack", HELD["gamma"] == [], HELD)

HELD["alpha"] = ["a1"]; HELD["gamma"] = ["g3"]; DOWN.add("beta"); shown.clear()
client.held_all(SID, "site-builder", shown.append)
check("held: a board that is down hides no other board's notice, the own board's comes first", shown == ["[notice a1]", "[notice g3]"], shown)
check("held: each board's lines were acknowledged to the board they came from", HELD == {"alpha": [], "beta": [], "gamma": []}, HELD)
DOWN.clear(); shown.clear(); calls.clear()
client.held_all("", "", shown.append)
check("held: no session id asks nothing and prints nothing", shown == [] and calls == [], (shown, calls))

# ---- the budget is a real cap
HELD["gamma"] = ["g4"]; shown.clear(); calls.clear()
client.held_all(SID, "site-builder", shown.append, budget=0.0)
check("held: with no budget left no board is asked", calls == [] and shown == [], calls)

# ---- real conditions: a slow board, the budget running out partway, a failing ack
def acked_boards(): return [x["board"] for x in calls if x["body"] and "ack" in x["body"]]

HELD.update({"alpha": ["a5"], "beta": ["b5"], "gamma": ["g5"]}); SLOW["beta"] = 10.0; shown.clear(); calls.clear()
t0 = time.monotonic(); client.held_all(SID, "site-builder", shown.append); took = time.monotonic() - t0
check("slow board: one that answers after the per-call limit (3 s) hands over nothing, and the boards after it are still asked", shown == ["[notice a5]", "[notice g5]"], shown)
check("slow board: that call was cut at the limit, not left to run", took < 3.0 + 1.5 and max(x["timeout"] for x in calls if x["board"] == "beta") <= 3.0 + 0.01, (took, calls))
check("slow board: its notice stays held (not acknowledged), the others' are acknowledged to their own boards", HELD == {"alpha": [], "beta": ["b5"], "gamma": []} and acked_boards() == ["alpha", "gamma"], (HELD, acked_boards()))
SLOW["beta"] = 0.0

HELD.update({"alpha": ["a6"], "beta": ["b6"], "gamma": ["g6"]}); SLOW["beta"] = 10.0; shown.clear(); calls.clear()
t0 = time.monotonic(); client.held_all(SID, "site-builder", shown.append, budget=1.0); took = time.monotonic() - t0
check("budget runs out partway: the board answered first stays printed and acknowledged, the slow one takes the rest, the board after it is not asked, nothing raises",
      shown == ["[notice a6]"] and acked_boards() == ["alpha"] and not [x for x in calls if x["board"] == "gamma"] and took < 1.0 + 1.0, (shown, acked_boards(), took, [x["board"] for x in calls]))
check("budget runs out partway: no call was given more than the time left", all(x["timeout"] <= 1.0 + 0.01 for x in calls), [(x["board"], x["timeout"]) for x in calls])
check("budget runs out partway: the notices not reached stay held", HELD == {"alpha": [], "beta": ["b6"], "gamma": ["g6"]}, HELD)
SLOW["beta"] = 0.0; HELD.update({n: [] for n in URL})

HELD.update({"alpha": ["a7"], "beta": ["b7"], "gamma": ["g7"]}); FAILACK.add("beta"); shown.clear(); calls.clear()
client.held_all(SID, "site-builder", shown.append)
check("failing ack: a board whose ack fails does not stop the next board, whose notice is printed and acknowledged", shown == ["[notice a7]", "[notice b7]", "[notice g7]"] and acked_boards() == ["alpha", "beta", "gamma"] and HELD == {"alpha": [], "beta": ["b7"], "gamma": []}, (shown, acked_boards(), HELD))
FAILACK.clear(); HELD.update({n: [] for n in URL})

HELD.update({"alpha": ["a8"], "beta": ["b8"], "gamma": ["g8"]}); shown.clear(); calls.clear()
def bad_show(t):
    if "b8" in t: raise OSError("stdout closed")
    shown.append(t)
client.held_all(SID, "site-builder", bad_show)
check("a print that raises on one board leaves that board's ack unsent and stops no other board", shown == ["[notice a8]", "[notice g8]"] and HELD == {"alpha": [], "beta": ["b8"], "gamma": []}, (shown, HELD))
HELD.update({n: [] for n in URL})

# ---- the own board found unreachable earlier in the prompt: it is skipped, the other boards are still asked
HELD.update({"alpha": ["a9"], "beta": ["b9"], "gamma": ["g9"]}); shown.clear(); calls.clear()
client.held_all(SID, "site-builder", shown.append, skip_own=True)
check("skip_own: the own board is not asked, another board's notice is printed and acknowledged to it", shown == ["[notice b9]", "[notice g9]"] and "alpha" not in [x["board"] for x in calls] and HELD["alpha"] == ["a9"], (shown, [x["board"] for x in calls]))
HELD.update({n: [] for n in URL})

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
