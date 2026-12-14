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
import contextlib, io, json, os, pathlib, sys, time, urllib.error, urllib.parse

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
calls: list[dict] = []
SID = "0123abcd-0123-4abc-8abc-0123456789ab"


class _Resp:
    def __init__(self, status, body): self.status, self._b = status, body.encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def fake_urlopen(req, timeout=0):
    u = urllib.parse.urlsplit(req.full_url)
    hdr = {k.lower(): v for k, v in req.header_items()}
    body = json.loads(req.data) if req.data else None
    board = HOST[u.hostname]
    calls.append({"board": board, "path": u.path, "auth": hdr.get("authorization", ""), "body": body, "timeout": timeout})
    if board in DOWN: raise urllib.error.URLError("connection refused")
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
    check(f"{' '.join(form)} --board all: every board asked once, the own first, each with its own token", [(x["board"], x["auth"]) for x in c] == [(n, "Bearer " + TOK[n]) for n in ("alpha", "beta", "gamma")], c)
    check(f"{' '.join(form)} --board all: each board's report stands under a line naming the board", all(f"board {n}:" in out for n in URL), out)
rc, out, err, c = run("get", "holds", "--board", "beta")
check("get holds --board <name>: that board only", rc == 0 and [x["board"] for x in c] == ["beta"], (rc, out, c))

DOWN.add("beta")
rc, out, err, c = run("get", "holds", "--board", "all")
check("all: a board that is down is named, never read as nothing parked, and does not hide another board's item", rc == 0 and "gamma#7" in out and "no answer from beta" in out and "not nothing" in out, (rc, out))
DOWN.update(URL)
rc, out, err, c = run("get", "holds", "--board", "all")
check("all: no board answered: the failure of a single read, exit 1", rc == 1 and out.startswith("["), (rc, out))
DOWN.clear()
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

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
