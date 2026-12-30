"""Scenario test for the board of a command-line client call (stackshot/fleet/client.py): every get, post and message goes to one board, named by `--board <name>` or by the item id, and a call carries that board's address and token.

Two boards are made up in a scratch folder: the machine's own board (`alpha`, its address and token in the process's config) and a second board (`beta`, a folder of `[board_create] boards_dir` with a
`puller/stackshot.toml`, its own address and its own client token), and a third whose token file is missing. The HTTP boundary (`urllib.request.urlopen`) is a fake that records the address and the Bearer of each
call and answers by address; nothing is called over a network and no real board or token is read.

Covers:
  * the id forms: `alpha#N` and a bare `N` on the own board, `beta#N`, `beta#sN`, `sN` and a bare `N` with `--board beta`; the id goes to the board as `board#N`;
  * inference: a full id names the board with no flag; `sN` is asked of each board and goes to the one that has it, and is refused (naming the flag) when two have it; a bare number with no flag stays on the own board;
  * the refusals: a board name the machine does not have (the flag's or an id's) names the known boards and the flag, and makes no call; an id of one board with the flag of another; a flag with no value or given twice;
    a command that works on this machine's own secrets takes no flag; a board whose token file is missing says which file;
  * the call carries the board's own address and token (get, `get answer`, message, post question), never the other board's, and neither $STACKSHOT_URL nor $STACKSHOT_CLIENT_PASS to another board; no token is printed;
  * a value that reads like the flag stays a value; s#N, capitals in an id or a board name, the flag with an own-board id, and a board that is down while an sN is probed;
  * a project held by another board: a post that names its project (`--project`, job-failed's fourth word, project-agent's first) and a message to a page key (projects/<slug>; a session's name asks no roster) goes to that board when no `--board` says otherwise; `--board` wins; the reads of such a project (`get project`, `get agent-name`, `get project-fields`, `projects fields` from a box whose server is elsewhere) go to the same board; a roster that is not reached, does not list the project or names a board this machine does not have leaves the call on the own board, with one `roster fallback: client <project>` line;
  * `post job-gap open ... --repo R [--project P]`: the project, when given, picks the board as for any post (the body carries no project); with none the call stays on the own board; `post job-gap clear` that closes nothing on the own board is tried on each other board of this machine like `job-ok`, prints the ids closed there, and exits 0; a `job-ok` or a clear that closed nothing anywhere while another board is not reached or answers an error exits 1; `--board` makes either call go to that board only;
  * `post anchor-add -`: the JSON's project picks the board as for any post (the body goes unchanged); `--board` wins; a project the roster does not list, or a roster that is down, keeps the own board; `post question-close --request-id T` that answers "no question for that token" on the own board is tried on each other board (the first that knows the token answers); a closed or an already-closed answer, an error and `--board` stop at the board asked, and an error of another board is said on stderr and never fails the call;
  * a 400 or 404 names the board the call went to and the flag, and a library call (no command line) gets the server's text as it was.

    tests/run-suite client_boards        -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, urllib.error, urllib.parse

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="clientboards-"); T = pathlib.Path(tmp)
fails = []; ran = []


def I(board, rest):
    return f"{board}#{rest}"


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


MAIN_URL, DEV_URL = "http://main.invalid:8020", "http://dev.invalid:18050"
MAIN_TOK, DEV_TOK, PASS = "main-token-aaaaaaaaaaaa", "dev-token-bbbbbbbbbbbbb", "ssp_pass-cccccccccccc"
(T / "main-secrets").mkdir(); (T / "main-secrets/client.token").write_text(MAIN_TOK + "\n")
(T / "stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/main-secrets"\nstore = "{T}/store"\nstate = "{T}/state"\n[client]\nurl = "{MAIN_URL}"\n[instance]\nboard_url = "https://board.invalid/alpha"\n[board_create]\nboards_dir = "{T}/boards"\n')
for name, url, tok in (("beta", DEV_URL, DEV_TOK), ("zeta-nocred", "http://zeta-nocred.invalid:1", None)):
    (T / f"boards/{name}/puller").mkdir(parents=True); (T / f"boards/{name}/secrets").mkdir()
    (T / f"boards/{name}/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/{name}/secrets"\n[client]\nurl = "{url}"\n')
    if tok: (T / f"boards/{name}/secrets/client.token").write_text(tok + "\n")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

from stackshot.fleet import client

# what each board holds, by the key the fake is asked: the own board has item 2325 (and an old item s69), beta has item 795 (store id s795) and an old item s69 too
HAS = {"main.invalid": {I("board", "2325"), "g2325", "s69"}, "dev.invalid": {I("board", "795"), "s795", I("board", "12"), "s69", I("beta", "s795")}, "override.invalid": {I("board", "2325")}}
calls: list[dict] = []
roster_calls: list[dict] = []     # the reads of `get roster` a call makes to find a project's board: kept apart, so `calls` stays the call the command is about
QCLOSE: dict[str, tuple] = {}     # what a question-close answers, by the host it is sent to: (status, document); a host not in it knows no such token
CLEARED: dict[str, list] = {}   # the ids a job-gap clear closes, by the host it is sent to
BROKEN: dict[str, int] = {}     # the hosts that fail a job-ok or a job-gap call: the status they answer, 0 = not reached
UP: set[str] = set()     # down.invalid (the board zz-down) is not reached unless it is in here
ROSTER = {"mode": "ok", "doc": {}, "only": ""}     # what the own board's roster read answers: ok (doc), down (not reached) or 503
printed: list[str] = []      # everything the commands wrote, for the check that no token is among it


class _Resp:
    def __init__(self, status, body): self.status, self._b = status, body.encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def fake_urlopen(req, timeout=0):
    u = urllib.parse.urlsplit(req.full_url); q = urllib.parse.parse_qs(u.query)
    hdr = {k.lower(): v for k, v in req.header_items()}
    body = json.loads(req.data) if req.data else None
    key = (q.get("key") or [""])[0]
    if u.path == "/client/roster":
        roster_calls.append({"host": u.hostname, "auth": hdr.get("authorization", ""), "timeout": timeout})
        if ROSTER["only"] and hdr.get("authorization", "") != "Bearer " + ROSTER["only"]: raise urllib.error.HTTPError(req.full_url, 401, "x", {}, io.BytesIO(b"not opened to this credential"))
        if ROSTER["mode"] == "down": raise urllib.error.URLError("connection refused")
        if ROSTER["mode"] == "503": raise urllib.error.HTTPError(req.full_url, 503, "x", {}, io.BytesIO(b"the roster is not readable"))
        return _Resp(200, json.dumps(ROSTER["doc"]))
    calls.append({"host": u.hostname, "path": u.path, "key": key, "auth": hdr.get("authorization", ""), "body": body, "timeout": timeout})
    if u.hostname == "down.invalid" and u.hostname not in UP: raise urllib.error.URLError("connection refused")
    kn = key.lower()
    if re.fullmatch(r"[a-z]#[0-9]+", kn): kn = kn.replace("#", "")      # the server reads any case, and s#5 as s5
    if u.path in ("/client/item-record", "/client/answer"):
        if kn in HAS[u.hostname]: return _Resp(200, json.dumps({"id": key}))
        raise urllib.error.HTTPError(req.full_url, 404 if kn.startswith(("board#", "s", "g")) else 400, "x", {}, io.BytesIO((f"no item {key}" if key.startswith(("board#", "s", "g")) else "bad item id").encode()))
    if u.path == "/client/open-records":
        if u.hostname in BROKEN:
            if not BROKEN[u.hostname]: raise urllib.error.URLError("connection refused")
            raise urllib.error.HTTPError(req.full_url, BROKEN[u.hostname], "x", {}, io.BytesIO(b"the anchors file does not read"))
        return _Resp(200, json.dumps({"session": key, "total": 1, "truncated": False, "unreadable": [], "items": [{"id": u.hostname}]}))
    if u.path == "/client/message": return _Resp(200, json.dumps({"result": "delivered"}))
    if u.path == "/client/question": return _Resp(200, json.dumps({"item": I("x", "1")}))
    if u.path in ("/client/job-ok", "/client/job-gap") and u.hostname in BROKEN:
        st = BROKEN[u.hostname]
        if not st: raise urllib.error.URLError("connection refused")
        raise urllib.error.HTTPError(req.full_url, st, "x", {}, io.BytesIO(json.dumps({"error": f"refused with {st}"}).encode()))
    if u.path == "/client/job-ok": return _Resp(200, json.dumps({"unit": body["unit"], "host": body["host"], "closed": CLEARED.get(u.hostname, []), "note": ""}))
    if u.path == "/client/job-gap":
        if body and body.get("action") == "clear": return _Resp(200, json.dumps({"timer": body["timer"], "code": body["code"], "cleared": CLEARED.get(u.hostname, []), "note": ""}))
        return _Resp(200, json.dumps({"item": I("x", "3"), "timer": body["timer"], "code": body["code"]}))
    if u.path == "/client/anchor-add": return _Resp(200, json.dumps({"result": f"anchors of {body['project']} on {u.hostname}"}))
    if u.path == "/client/question-close":
        st, doc = QCLOSE.get(u.hostname, (200, {"item": "", "closed": False, "note": "no question for that token; nothing closed"}))
        if st != 200: raise urllib.error.HTTPError(req.full_url, st, "x", {}, io.BytesIO(json.dumps(doc).encode()))
        return _Resp(200, json.dumps(doc))
    if u.path in ("/client/item-open", "/client/job-failed"): return _Resp(200, json.dumps({"item": I("x", "2")}))
    return _Resp(200, "{}")


client.urllib.request.urlopen = fake_urlopen


def run(*argv, stdin=""):
    """(exit code, stdout, stderr, the calls made)."""
    calls.clear(); roster_calls.clear(); out, err = io.StringIO(), io.StringIO(); old = sys.stdin; sys.stdin = io.StringIO(stdin)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", *argv])
    finally: sys.stdin = old
    printed.append(out.getvalue() + err.getvalue())
    return rc, out.getvalue(), err.getvalue(), list(calls)


def went(c, host, tok, key=None):
    return len(c) == 1 and c[0]["host"] == host and c[0]["auth"] == "Bearer " + tok and (key is None or c[0]["key"] == key)


# ---- the id forms and the board each names
rc, out, err, c = run("get", "item-record", I("alpha", "2325"))
check("alpha#N is the own board, sent as board#N, with its token", rc == 0 and went(c, "main.invalid", MAIN_TOK, I("board", "2325")), (rc, c))
rc, out, err, c = run("get", "item-record", "2325")
check("a bare number with no flag stays on the own board (and reads: it is sent as board#N)", rc == 0 and went(c, "main.invalid", MAIN_TOK, I("board", "2325")), (rc, c))
rc, out, err, c = run("get", "item-record", "#2325")
check("#N is a bare number too", rc == 0 and went(c, "main.invalid", MAIN_TOK, I("board", "2325")), (rc, c))
rc, out, err, c = run("get", "item-record", I("beta", "795"))
check("beta#N goes to the second board, its address and its token", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("get", "item-record", "795", "--board", "beta")
check("a bare number with --board beta is that board's", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("--board", "beta", "get", "item-record", "795")
check("the flag may stand anywhere on the line", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("get", "item-record", "795", "--board=beta")
check("--board=<name> reads too", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("get", "item-record", "795", "--board", "alpha")
check("--board alpha is the own board (its 404 for an item it has not)", rc == 1 and went(c, "main.invalid", MAIN_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("get", "item-record", "2325", "--board", "main")
check("`main` also names the own board", rc == 0 and went(c, "main.invalid", MAIN_TOK, I("board", "2325")), (rc, c))
rc, out, err, c = run("get", "item-record", I("beta", "s795"))
check("beta#sN names the board and goes as it is written", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("beta", "s795")), (rc, c))

# ---- a temporary item's id keeps its own name; only a bare number is sent in the board's own form
TMP = I("board-tmp-x", "3")
rc, out, err, c = run("get", "item-record", TMP)
check("a temporary item's id with no flag goes as typed", len(c) == 1 and c[0]["key"] == TMP and c[0]["host"] == "main.invalid", (rc, c))
rc, out, err, c = run("get", "item-record", TMP, "--board", "beta")
check("a temporary item's id with --board beta goes as typed to beta", len(c) == 1 and c[0]["key"] == TMP and c[0]["host"] == "dev.invalid", (rc, c))
rc, out, err, c = run("get", "item-record", "3")
check("a bare 3 is still sent in the board's own form", len(c) == 1 and c[0]["key"] == I("board", "3"), (rc, c))
rc, out, err, c = run("get", "item-record", "3", "--board", "beta")
check("a bare 3 with --board beta is still sent in the board's own form", len(c) == 1 and c[0]["key"] == I("board", "3") and c[0]["host"] == "dev.invalid", (rc, c))

# ---- inference from a letter form
rc, out, err, c = run("get", "item-record", "s795")
check("sN is asked of each board and goes to the one that has it", rc == 0 and [x["host"] for x in c] == ["main.invalid", "dev.invalid", "dev.invalid"] and c[-1]["auth"] == "Bearer " + DEV_TOK and c[0]["auth"] == "Bearer " + MAIN_TOK, (rc, c))
rc, out, err, c = run("get", "item-record", "s69")
check("an sN that two boards have is refused, and the flag is named", rc == 1 and "--board" in err and "alpha" in err and "beta" in err, err)
rc, out, err, c = run("get", "item-record", "s69", "--board", "beta")
check("the flag settles an sN two boards have", rc == 0 and went(c, "dev.invalid", DEV_TOK, "s69"), (rc, c))
rc, out, err, c = run("get", "item-record", "s7000")
check("an sN no board has goes to the own board, as ever (its 404)", rc == 1 and c[-1]["host"] == "main.invalid" and "404" in out + err, (rc, c, out, err))

# ---- get answer takes the same ids
rc, out, err, c = run("get", "answer", I("beta", "795"))
check("get answer infers the board from the id", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")) and c[0]["path"] == "/client/answer", (rc, c))
rc, out, err, c = run("get", "answer", "2325")
check("get answer with a bare number is the own board's", rc == 0 and went(c, "main.invalid", MAIN_TOK, I("board", "2325")), (rc, c))

# ---- refusals
rc, out, err, c = run("get", "item-record", "795", "--board", "nope")
check("an unknown board is refused with the known boards and the flag, and nothing is called", rc == 1 and not c and "alpha, beta" in err and "--board" in err and "nope" in err, (rc, err))
rc, out, err, c = run("get", "item-record", I("nope", "12"))
check("an id of an unknown board is refused the same way", rc == 1 and not c and "alpha, beta" in err, (rc, err))
rc, out, err, c = run("get", "item-record", I("beta", "795"), "--board", "alpha")
check("an id of one board with the flag of another is refused", rc == 1 and not c and "beta" in err and "alpha" in err, (rc, err))
rc, out, err, c = run("get", "item-record", "795", "--board")
check("--board with no value is refused and names the known boards", rc == 1 and not c and "alpha, beta" in err, (rc, err))
rc, out, err, c = run("get", "item-record", "795", "--board", "alpha", "--board", "beta")
check("--board given twice is refused", rc == 1 and not c and "more than once" in err, (rc, err))
rc, out, err, c = run("list", "--board", "beta")
check("a command of this machine's own secrets takes no flag", rc == 1 and not c and "takes no --board" in err, (rc, err))
rc, out, err, c = run("get", "item-record", "1", "--board", "zeta-nocred")
check("a board whose token file is missing says which file, and nothing is called", rc == 1 and not c and str(T / "boards/zeta-nocred/secrets/client.token") in err and "missing" in err, (rc, err))

# ---- message and question carry the board's address and token
rc, out, err, c = run("message", "someone", "hello", "--sender", "tester", "--board", "beta")
check("message --board goes to the second board, with its token and the body as it is", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/message" and c[0]["body"]["to"] == "someone" and "--board" not in json.dumps(c[0]["body"]), (rc, c))
rc, out, err, c = run("message", "someone", "hello", "--sender", "tester")
check("message with no flag is the own board's", rc == 0 and went(c, "main.invalid", MAIN_TOK), (rc, c))
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "a?", "--subject", "s", "--request-id", "r1", "--board", "beta", stdin="the text")
check("post question --board goes to the second board, with its token", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/question" and c[0]["body"]["project"] == "p", (rc, c, err))
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "a?", "--subject", "s", "--request-id", "r1", stdin="the text")
check("post question with no flag is the own board's", rc == 0 and went(c, "main.invalid", MAIN_TOK), (rc, c, err))
rc, out, err, c = run("holds", "--board", "beta")
check("holds, a plain read of a board, takes the flag", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/holds", (rc, c, err))

# ---- the pass and the address of the own board are not the second board's
os.environ["STACKSHOT_URL"] = "http://override.invalid:9"; os.environ["STACKSHOT_CLIENT_PASS"] = PASS
rc, out, err, c = run("get", "item-record", I("beta", "795"))
check("$STACKSHOT_URL and $STACKSHOT_CLIENT_PASS never go to another board", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("get", "item-record", I("alpha", "2325"))
check("the own board still sends the pass and the address that are its own", rc == 0 and went(c, "override.invalid", PASS, I("board", "2325")), (rc, c))
os.environ.pop("STACKSHOT_URL"); os.environ.pop("STACKSHOT_CLIENT_PASS")

# ---- errors name the board and the flag; a library call is untouched
rc, out, err, c = run("get", "item-record", I("alpha", "9999"))
check("a 404 names the board the call went to and the flag", rc == 1 and "went to the board alpha" in out + err and "--board <alpha|beta|zeta-nocred>" in out + err, (out, err))
rc, out, err, c = run("get", "item-record", I("beta", "9999"))
check("a 404 on the second board names that board", "went to the board beta" in out + err, (out, err))
client._CALL.clear()
st, body = client.get("item-record", I("board", "9999"))
check("a library call's error is the server's text as it was", st == 404 and body == "no item " + I("board", "9999"), (st, body))

# ---- a flag is only a flag: a value that reads like it stays a value
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "--board=beta", "--subject", "s", "--request-id", "r1", stdin="the text")
check("--board=<x> as the value of another option is that value, not the flag", rc == 0 and went(c, "main.invalid", MAIN_TOK) and c[0]["body"]["ask"] == "--board=beta", (rc, c, err))
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "--board", "--subject", "s", "--request-id", "r1", "--board", "beta", stdin="the text")
check("--board as the value of another option is that value; the real flag still works", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["body"]["ask"] == "--board", (rc, c, err))
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "a --board beta b", "--subject", "s", "--request-id", "r1", stdin="the text")
check("a value that holds the words --board beta stays whole and names no board", rc == 0 and went(c, "main.invalid", MAIN_TOK) and c[0]["body"]["ask"] == "a --board beta b", (rc, c, err))
rc, out, err, c = run("message", "someone", "x --board beta y", "--sender", "tester")
check("message text that holds the words --board beta is sent whole to the own board", rc == 0 and went(c, "main.invalid", MAIN_TOK) and c[0]["body"]["text"] == "x --board beta y", (rc, c, err))
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "a?", "--subject", "s", "--request-id", "r1", "--test", "--board", "beta", stdin="the text")
check("the flag after a bare switch (--test) is still the flag", rc == 0 and went(c, "dev.invalid", DEV_TOK), (rc, c, err))

# ---- the other id forms and cases
rc, out, err, c = run("get", "item-record", I("s", "795"))
check("s#<n> is asked of each board and goes, as typed, to the one that has it", rc == 0 and [x["host"] for x in c] == ["main.invalid", "dev.invalid", "dev.invalid"] and c[-1]["key"] == I("s", "795") and c[-1]["auth"] == "Bearer " + DEV_TOK, (rc, c))
rc, out, err, c = run("get", "item-record", "S795")
check("S795 (capital) is the same sN and goes as typed to the board that has it", rc == 0 and [x["host"] for x in c] == ["main.invalid", "dev.invalid", "dev.invalid"] and c[-1]["key"] == "S795", (rc, c))
rc, out, err, c = run("get", "item-record", I("Board", "2325"))
check("a capitalized own-board id is the own board's and goes as typed (a board reads any case)", rc == 0 and went(c, "main.invalid", MAIN_TOK, I("Board", "2325")), (rc, c))
rc, out, err, c = run("get", "item-record", I("Beta", "795"))
check("a capitalized board name names the board beta whatever the case and goes in the board's own form", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "795")), (rc, c))
rc, out, err, c = run("get", "item-record", I("BETA", "795"), "--board", "alpha")
check("an id of one board with the flag of another is refused whatever the case", rc == 1 and not c and "beta" in err and "alpha" in err, (rc, err))
rc, out, err, c = run("get", "item-record", I("board", "12"), "--board", "beta")
check("an own-board id with --board beta: `board` is no board's name, the flag wins and the id goes as typed", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("board", "12")), (rc, c, err))
rc, out, err, c = run("get", "item-record", I("Board", "12"), "--board", "beta")
check("a capitalized own-board id with --board beta: the flag wins whatever the case", rc == 0 and went(c, "dev.invalid", DEV_TOK, I("Board", "12")), (rc, c, err))
rc, out, err, c = run("get", "item-record", I("Board-Tmp-X", "3"), "--board", "beta")
check("a temporary item's id keeps its own case and name", len(c) == 1 and c[0]["key"] == I("Board-Tmp-X", "3") and c[0]["host"] == "dev.invalid", (rc, c))

# ---- a board that is down does not hold up an sN
(T / "boards/zz-down/puller").mkdir(parents=True); (T / "boards/zz-down/secrets").mkdir()
(T / "boards/zz-down/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/zz-down/secrets"\n[client]\nurl = "http://down.invalid:1"\n')
(T / "boards/zz-down/secrets/client.token").write_text("down-token-dddddddddddd\n")
rc, out, err, c = run("get", "item-record", "s795")
probes = c[:-1]
check("an sN is found on the board that has it though another board is down", rc == 0 and c[-1]["host"] == "dev.invalid" and c[-1]["auth"] == "Bearer " + DEV_TOK, (rc, c, err))
check("a board that is down is asked once, and no probe waits longer than 3 s", [x["host"] for x in probes].count("down.invalid") == 1 and all(x["timeout"] <= 3 for x in probes), [(x["host"], x["timeout"]) for x in c])
rc, out, err, c = run("get", "item-record", "s7000")
check("an sN that no board answers goes to the own board with a down board among them", rc == 1 and c[-1]["host"] == "main.invalid", (rc, c))

# ---- a project held by another board makes that board the call's default; --board still wins; a roster that does not answer changes nothing
ROSTER["doc"] = {"schema": 1, "board": "alpha", "agents": {}, "projects": {"projects/dev": {"board": "beta", "id": "prj_dev"}, "prj_dev": {"board": "beta", "id": "prj_dev"},
                 "projects/own": {"board": "alpha", "id": "prj_own"}, "projects/nocred": {"board": "zeta-nocred", "id": "prj_nc"}, "projects/gone": {"board": "elsewhere", "id": "prj_g"}}}
ITEM = ("post", "item-open", "probe:x", "--subject", "s", "--mover", "m", "--step", "m: do", "--line", "l")
rc, out, err, c = run(*ITEM, "--project", "projects/dev")
check("post item-open --project of a project the roster puts on beta goes to beta, with its token", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/item-open" and c[0]["body"]["project"] == "projects/dev", (rc, c, err))
check("the board of the project is read from the own board's roster, with the own token", len(roster_calls) == 1 and roster_calls[0]["host"] == "main.invalid" and roster_calls[0]["auth"] == "Bearer " + MAIN_TOK, roster_calls)
rc, out, err, c = run(*ITEM, "--project", "prj_dev")
check("a project named by its id reads the same", rc == 0 and went(c, "dev.invalid", DEV_TOK), (rc, c, err))
rc, out, err, c = run(*ITEM, "--project", "projects/dev", "--board", "alpha")
check("an explicit --board wins over the project's board, and the roster is not asked", rc == 0 and went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = run(*ITEM, "--project", "projects/own")
check("a project of the own board stays on the own board, with no line on stderr", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback" not in err, (rc, c, err))
rc, out, err, c = run("job-failed", "unit.service", "host1", "2026-12-01T00:00:00Z", "projects/dev")
check("job-failed names its project as the fourth positional: beta's", len(c) == 1 and c[0]["host"] == "dev.invalid" and c[0]["auth"] == "Bearer " + DEV_TOK, (rc, c, err))
rc, out, err, c = run("job-failed", "unit.service", "host1", "2026-12-01T00:00:00Z", "-")
check("job-failed with `-` for the project asks no roster and goes to the own board", len(c) == 1 and c[0]["host"] == "main.invalid" and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = run("post", "project-agent", "projects/dev", "agent-x", "--role", "builder", "--back", "--mandate", "m", "--sender", "tester")
check("post project-agent names its project first: beta's", len(c) == 1 and c[0]["host"] == "dev.invalid", (rc, c, err))
rc, out, err, c = run("get", "project", "projects/dev")
check("get project reads the board that post project-agent writes (the read-back of a registration): beta's", len(c) == 1 and c[0]["host"] == "dev.invalid" and c[0]["auth"] == "Bearer " + DEV_TOK, (rc, c, err))
rc, out, err, c = run("get", "agent-name", "projects/dev", "dev-x")
check("get agent-name checks names on the board that post project-agent writes: beta's", went(c, "dev.invalid", DEV_TOK, "projects/dev"), (rc, c, err))
rc, out, err, c = run("get", "project-fields", "prj_dev")
check("get project-fields reads the board that holds the project: beta's", went(c, "dev.invalid", DEV_TOK, "prj_dev"), (rc, c, err))
rc, out, err, c = run("get", "project", "projects/dev", "--board", "alpha")
check("get project with --board alpha wins: the own board, no roster read", went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = run("get", "project", "projects/own")
check("get project of an own-board project stays, with no roster line", went(c, "main.invalid", MAIN_TOK) and "roster fallback" not in err, (rc, c, err))
rc, out, err, c = run("get", "project", "projects/nobody")
check("get project of a project no board lists stays on the own board", went(c, "main.invalid", MAIN_TOK), (rc, c, err))
client._CALL.clear(); calls.clear()
from stackshot.projects import projects as prj
got, c, left = prj._server_fields("projects/dev"), list(calls), dict(client._CALL)
check("`projects fields` on a box whose server is elsewhere reads the holding board, and leaves the call's board as it was", went(c, "dev.invalid", DEV_TOK, "projects/dev") and not left, (got, c, left))
# message: a page key held by another board is sent to that board with no --board (release.sh's report goes to the page's own board, where its agents are)
rc, out, err, c = run("message", "projects/dev", "released", "--sender", "release")
check("message to a page key held only by beta goes to beta, with its token", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/message" and c[0]["body"]["to"] == "projects/dev", (rc, c, err))
rc, out, err, c = run("message", "projects/dev", "released", "--sender", "release", "--release", "red", "--pr", "https://example.invalid/pull/1")
check("message --release red --pr to that page keeps its body and goes to beta", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["body"].get("release") == "red" and c[0]["body"].get("pr"), (rc, c, err))
rc, out, err, c = run("message", "projects/dev", "released", "--sender", "release", "--board", "alpha")
check("message to that page with an explicit --board alpha wins: the own board, no roster read", rc == 0 and went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = run("message", "projects/own", "released", "--sender", "release")
check("message to a page of the own board stays on the own board, with no roster line on stderr", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback" not in err, (rc, c, err))
rc, out, err, c = run("message", "some-session", "hello", "--sender", "tester")
check("message to a session's name stays on the own board and asks no roster", rc == 0 and went(c, "main.invalid", MAIN_TOK) and not roster_calls and not err, (rc, c, roster_calls, err))
rc, out, err, c = run("message", "projects/nobody", "hello", "--sender", "tester")
check("message to a page no board holds stays on the own board", rc == 0 and went(c, "main.invalid", MAIN_TOK), (rc, c, err))
ROSTER["only"] = MAIN_TOK; os.environ["STACKSHOT_CLIENT_PASS"] = PASS
try:
    rc, out, err, c = run("post", "project-agent-rename", "projects/dev", "old-name", "new-name", "--sender", "tester")
    check("a pass in the environment: the roster is read with the machine's token (a pass is refused there), and the rename goes to the board that holds the project", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/project-agent-rename" and "roster fallback" not in err, (rc, c, err))
    check("the roster read carried the machine's token, not the pass", len(roster_calls) == 1 and roster_calls[0]["auth"] == "Bearer " + MAIN_TOK, roster_calls)
    rc, out, err, c = run("post", "project-agent-rename", "projects/own", "old-name", "new-name", "--sender", "tester")
    check("a pass in the environment: a project of the own board still goes there with the pass", rc == 0 and went(c, "main.invalid", PASS), (rc, c, err))
finally:
    ROSTER["only"] = ""; os.environ.pop("STACKSHOT_CLIENT_PASS", None)
# ---- a pass of another board, supplied as $STACKSHOT_CLIENT_PASS_<BOARD>, is that board's alone
BPASS, GPASS = "ssp_beta-dddddddddddd", "ssp_gamma-eeeeeeeeeee"
RENAME = ("post", "project-agent-rename", "projects/dev", "old-name", "new-name", "--sender", "tester", "--board", "beta")
ROSTER["only"] = MAIN_TOK
try:
    os.environ["STACKSHOT_CLIENT_PASS_BETA"] = BPASS
    rc, out, err, c = run(*RENAME)
    check("a rename routed to another board carries that board's pass when $STACKSHOT_CLIENT_PASS_<BOARD> is set, not the board's token", rc == 0 and went(c, "dev.invalid", BPASS) and c[0]["path"] == "/client/project-agent-rename", (rc, c, err))
    rc, out, err, c = run("get", "item-record", I("beta", "795"))
    check("a read routed to the board with the per-board pass set carries it too (the same send as the own pass)", rc == 0 and went(c, "dev.invalid", BPASS), (rc, c))
    os.environ["STACKSHOT_CLIENT_PASS"] = PASS
    rc, out, err, c = run(*RENAME)
    check("the home pass never goes to another board: the per-board pass does", rc == 0 and went(c, "dev.invalid", BPASS), (rc, c))
    os.environ.pop("STACKSHOT_CLIENT_PASS_BETA")
    rc, out, err, c = run(*RENAME)
    check("with the home pass set and no per-board variable, the board's token goes", rc == 0 and went(c, "dev.invalid", DEV_TOK), (rc, c))
    os.environ.pop("STACKSHOT_CLIENT_PASS")
    rc, out, err, c = run(*RENAME)
    check("an unset per-board variable keeps the board's token", rc == 0 and went(c, "dev.invalid", DEV_TOK), (rc, c))
    os.environ["STACKSHOT_CLIENT_PASS_GAMMA"] = GPASS; os.environ["STACKSHOT_CLIENT_PASS_BETA"] = "   "
    rc, out, err, c = run(*RENAME)
    check("a variable of a third board is not used, and a blank one of this board changes nothing", rc == 0 and went(c, "dev.invalid", DEV_TOK), (rc, c))
    os.environ.pop("STACKSHOT_CLIENT_PASS_GAMMA"); os.environ["STACKSHOT_CLIENT_PASS_BETA"] = BPASS
    rc, out, err, c = run("post", "project-agent-rename", "projects/own", "old-name", "new-name", "--sender", "tester")
    check("the per-board pass is not sent to the own board, and the roster read keeps the machine's token", rc == 0 and went(c, "main.invalid", MAIN_TOK) and roster_calls and all(r["auth"] == "Bearer " + MAIN_TOK for r in roster_calls), (rc, c, roster_calls))
    rc, out, err, c = run("post", "project-agent-rename", "projects/dev", "old-name", "new-name", "--sender", "tester")
    check("a rename routed by the roster to the other board carries the per-board pass; the roster read carried the token", rc == 0 and went(c, "dev.invalid", BPASS) and len(roster_calls) == 1 and roster_calls[0]["auth"] == "Bearer " + MAIN_TOK, (rc, c, roster_calls))
finally:
    ROSTER["only"] = ""
    for k in ("STACKSHOT_CLIENT_PASS", "STACKSHOT_CLIENT_PASS_BETA", "STACKSHOT_CLIENT_PASS_GAMMA"): os.environ.pop(k, None)
rc, out, err, c = run("post", "question", "--project", "p", "--ask", "--project projects/dev", "--subject", "s", "--request-id", "r1", stdin="t")
check("--project as the value of another option is that value: asks the roster about `p` only, and the call stays on the own board", rc == 0 and went(c, "main.invalid", MAIN_TOK) and c[0]["body"]["ask"] == "--project projects/dev", (rc, c, roster_calls))
rc, out, err, c = run("post", "question", "--project", "projects/nocred", "--ask", "a", "--subject", "s", "--request-id", "r1", stdin="t")
check("a project on a board this machine cannot call is refused as --board would, naming the token file, and nothing is posted", rc == 1 and not c and str(T / "boards/zeta-nocred/secrets/client.token") in err, (rc, err, c))
rc, out, err, c = run(*ITEM, "--project", "projects/gone")
check("a project on a board this machine does not have goes to the own board, as before, with the fallback line", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback: client projects/gone" in err, (rc, c, err))
rc, out, err, c = run(*ITEM, "--project", "projects/unlisted")
check("a project the roster does not list goes to the own board, as before, with the fallback line", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback: client projects/unlisted" in err, (rc, c, err))
ROSTER["mode"] = "down"
rc, out, err, c = run(*ITEM, "--project", "projects/dev")
check("a roster that cannot be reached: the call goes to the own board as before, with one fallback line", rc == 0 and went(c, "main.invalid", MAIN_TOK) and err.count("roster fallback: client projects/dev") == 1, (rc, c, err))
ROSTER["mode"] = "503"
rc, out, err, c = run(*ITEM, "--project", "projects/dev2")
check("a roster that answers 503: the same", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback: client projects/dev2" in err, (rc, c, err))
ROSTER["mode"] = "ok"; ROSTER["doc"] = {}
rc, out, err, c = run(*ITEM, "--project", "projects/dev3")
check("a roster with no project table: the same", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback: client projects/dev3" in err, (rc, c, err))
rc, out, err, c = run("get", "item-record", "2325")
check("a read with no project asks no roster", rc == 0 and went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))

# ---- job-gap: `open` takes --project and follows it; `clear` that closed nothing on the own board is tried on the other boards; --board wins
ROSTER["mode"] = "ok"; ROSTER["doc"] = {"schema": 1, "board": "alpha", "agents": {}, "projects": {"projects/dev": {"board": "beta", "id": "prj_dev"}, "projects/own": {"board": "alpha", "id": "prj_own"}}}
GAP = ("post", "job-gap", "open", "unit.timer", "no-lane", "--repo", "acme/jobs")
rc, out, err, c = run(*GAP, "--project", "projects/dev")
check("job-gap open --project of a project the roster puts on beta goes to beta, with its token", rc == 0 and out.strip() == I("x", "3") and len(c) == 1 and c[0]["path"] == "/client/job-gap" and went(c, "dev.invalid", DEV_TOK), (rc, out, c, err))
check("job-gap open: the body carries the repo and no project", c and c[0]["body"] == {"action": "open", "timer": "unit.timer", "code": "no-lane", "repo": "acme/jobs"}, c)
rc, out, err, c = run(*GAP)
check("job-gap open without --project goes to the own board and asks no roster", rc == 0 and len(c) == 1 and went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = run(*GAP, "--project", "projects/dev", "--board", "alpha")
check("job-gap open: an explicit --board wins over the project's board", rc == 0 and len(c) == 1 and went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = run(*GAP, "--project", "projects/own", "--detail", "d", "--sender", "tester")
check("job-gap open --project of an own-board project stays on the own board; detail and sender still go", rc == 0 and went(c, "main.invalid", MAIN_TOK) and c[0]["body"].get("detail") == "d" and c[0]["body"].get("sender") == "tester", (rc, c, err))
CLR = ("post", "job-gap", "clear", "unit.timer", "no-lane")
UP.add("down.invalid")     # every board that can be called answers, until the cases below say otherwise
CLEARED.clear(); CLEARED["dev.invalid"] = [I("beta", "41")]
rc, out, err, c = run(*CLR)
check("job-gap clear that closes nothing on the own board is sent to beta too and prints the ids beta closed", rc == 0 and out.split() == [I("beta", "41")] and [x["host"] for x in c[:2]] == ["main.invalid", "dev.invalid"] and went(c[1:2], "dev.invalid", DEV_TOK), (rc, out, c, err))
check("job-gap clear: a board with no token on this machine is skipped with a line on stderr", "zeta-nocred" in err, err)
CLEARED["main.invalid"] = [I("alpha", "7")]
rc, out, err, c = run(*CLR)
check("job-gap clear that closes an item on the own board stops there", rc == 0 and out.split() == [I("alpha", "7")] and len(c) == 1 and c[0]["host"] == "main.invalid", (rc, out, c))
CLEARED.clear()
rc, out, err, c = run(*CLR)
check("job-gap clear that closes nothing anywhere exits 0, prints no id and says so", rc == 0 and not out.strip() and "nothing was closed" in err, (rc, out, err))
CLEARED["dev.invalid"] = [I("beta", "41")]
rc, out, err, c = run(*CLR, "--board", "alpha")
check("job-gap clear with --board alpha is that board only", rc == 0 and not out.strip() and len(c) == 1 and c[0]["host"] == "main.invalid", (rc, out, c))
rc, out, err, c = run(*CLR, "--board", "beta")
check("job-gap clear with --board beta is that board only", rc == 0 and out.split() == [I("beta", "41")] and len(c) == 1 and went(c, "dev.invalid", DEV_TOK), (rc, out, c))
# ---- a job-gap clear or a job-ok that closed nothing anywhere while a board could not be asked fails, so the caller sends it again
OK = ("job-ok", "nightly.service", "box1", "2026-11-23T02:15:00Z")
for what, argv in (("job-gap clear", CLR), ("job-ok", OK)):
    for st, word in ((0, "[0]"), (500, "[500]"), (403, "[403]")):
        CLEARED.clear(); BROKEN.clear(); BROKEN["dev.invalid"] = st
        rc, out, err, c = run(*argv)
        check(f"{what} that closed nothing while beta answers {st} exits 1, naming the board and why", rc == 1 and not out.strip() and f"not {'cleared' if what == 'job-gap clear' else 'sent'} {word} board beta: " in err, (rc, out, err))
    CLEARED["main.invalid"] = [I("alpha", "7")]
    rc, out, err, c = run(*argv)
    check(f"{what} that the own board closes does not ask the failing board and exits 0", rc == 0 and out.split() == [I("alpha", "7")] and len(c) == 1, (rc, out, c, err))
    CLEARED.clear(); BROKEN.clear(); BROKEN["main.invalid"] = 503; BROKEN["dev.invalid"] = 500
    rc, out, err, c = run(*argv)
    check(f"{what} that the own board and beta both fail exits 1 with the own board's status", rc == 1 and "[503] refused with 503" in err, (rc, err))
    BROKEN.clear()
    rc, out, err, c = run(*argv)
    check(f"{what} that closed nothing while every board answers 200 exits 0", rc == 0 and not out.strip(), (rc, out, err))
UP.clear()
CLEARED["dev.invalid"] = [I("beta", "41")]
for what, argv in (("job-gap clear", CLR), ("job-ok", OK)):
    rc, out, err, c = run(*argv)
    check(f"{what} that beta closes while another board is down exits 0 with beta's ids", rc == 0 and out.split() == [I("beta", "41")] and "board zz-down [0]" in err, (rc, out, err))
CLEARED.clear(); ROSTER["doc"] = {}

# ---- anchor-add follows the JSON's project; question-close that found no token on the own board is tried on the other boards; --board wins
ROSTER["mode"] = "ok"; ROSTER["doc"] = {"schema": 1, "board": "alpha", "agents": {}, "projects": {"projects/dev": {"board": "beta", "id": "prj_dev"}, "projects/own": {"board": "alpha", "id": "prj_own"}}}
def anchors(project, *flags):
    return run("post", "anchor-add", "-", *flags, stdin=json.dumps({"project": project, "add": ["https://github.com/acme/jobs/pull/1"], "sender": "tester"}))
rc, out, err, c = anchors("projects/dev")
check("anchor-add of a project the roster puts on beta goes to beta, with its token, and the body is the JSON as sent", rc == 0 and went(c, "dev.invalid", DEV_TOK) and c[0]["path"] == "/client/anchor-add" and c[0]["body"]["project"] == "projects/dev" and out.strip() == "anchors of projects/dev on dev.invalid", (rc, out, c, err))
rc, out, err, c = anchors("projects/own")
check("anchor-add of an own-board project stays on the own board", rc == 0 and went(c, "main.invalid", MAIN_TOK), (rc, c, err))
rc, out, err, c = anchors("projects/dev", "--board", "alpha")
check("anchor-add: an explicit --board wins over the project's board and asks no roster", rc == 0 and went(c, "main.invalid", MAIN_TOK) and not roster_calls, (rc, c, roster_calls))
rc, out, err, c = anchors("projects/own", "--board", "beta")
check("anchor-add: --board beta wins over an own-board project", rc == 0 and went(c, "dev.invalid", DEV_TOK), (rc, c))
rc, out, err, c = anchors("projects/unlisted-anchor")
check("anchor-add of a project the roster does not list keeps the own board, with the fallback line", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback: client projects/unlisted" in err, (rc, c, err))
ROSTER["mode"] = "down"
rc, out, err, c = anchors("projects/dev-anchor")
check("anchor-add with a roster that is down is no failure: it goes to the own board", rc == 0 and went(c, "main.invalid", MAIN_TOK) and "roster fallback: client projects/dev" in err, (rc, c, err))
ROSTER["mode"] = "ok"
rc, out, err, c = run("post", "anchor-add", "-", stdin=json.dumps({"add": ["u"], "sender": "tester"}))
check("anchor-add with no project is refused as before, nothing sent and no roster read", rc == 1 and not c and not roster_calls, (rc, c, err))
QC = ("post", "question-close", "--request-id", "tok-1")
KNOWN = lambda b: (200, {"item": I(b, "55"), "closed": True, "note": f"{I(b, '55')} closed"})
QCLOSE.clear(); QCLOSE["dev.invalid"] = KNOWN("beta")
rc, out, err, c = run(*QC)
check("question-close that finds no token on the own board is sent to beta too and prints what beta answered", rc == 0 and out.strip() == "beta#55 closed" and [x["host"] for x in c[:2]] == ["main.invalid", "dev.invalid"] and went(c[1:2], "dev.invalid", DEV_TOK) and c[1]["body"] == c[0]["body"], (rc, out, c, err))
check("question-close: the first board that knows the token answers, the boards after it are not asked", [x["host"] for x in c] == ["main.invalid", "dev.invalid"], c)
QCLOSE["main.invalid"] = KNOWN("alpha")
rc, out, err, c = run(*QC)
check("question-close that closes the item on the own board stops there", rc == 0 and out.strip() == "alpha#55 closed" and len(c) == 1 and c[0]["host"] == "main.invalid", (rc, out, c))
QCLOSE["main.invalid"] = (200, {"item": "alpha#55", "closed": False, "note": "alpha#55 already closed"})
rc, out, err, c = run(*QC)
check("question-close that finds the item already closed on the own board stops there", rc == 0 and out.strip() == "alpha#55 already closed" and len(c) == 1, (rc, out, c))
QCLOSE["main.invalid"] = (400, {"error": "reason = one line of text"})
rc, out, err, c = run(*QC)
check("question-close that the own board refuses (400) is not tried elsewhere and fails", rc == 1 and len(c) == 1 and "reason = one line of text" in err, (rc, c, err))
QCLOSE["main.invalid"] = (503, {"error": "busy"})
rc, out, err, c = run(*QC)
check("question-close that the own board answers 503 to is not tried elsewhere and fails", rc == 1 and len(c) == 1, (rc, c, err))
QCLOSE.pop("main.invalid"); QCLOSE["dev.invalid"] = (500, {"error": "boom"})
rc, out, err, c = run(*QC)
check("question-close: an error of another board is said on stderr and the own board's answer stands (exit 0)", rc == 0 and "no question for that token" in out and "board beta [500]" in err and [x["host"] for x in c][:2] == ["main.invalid", "dev.invalid"], (rc, out, c, err))
QCLOSE.clear()
rc, out, err, c = run(*QC)
check("question-close that no board knows exits 0 with the server's note", rc == 0 and "no question for that token" in out and [x["host"] for x in c[:2]] == ["main.invalid", "dev.invalid"], (rc, out, c))
check("question-close: a board with no token on this machine and a board that is down are skipped with a line each on stderr, and the call is no failure", "zeta-nocred" in err and "board zz-down" in err, err)
QCLOSE["dev.invalid"] = KNOWN("beta")
rc, out, err, c = run(*QC, "--board", "alpha")
check("question-close with --board alpha is that board only", rc == 0 and "no question for that token" in out and len(c) == 1 and c[0]["host"] == "main.invalid", (rc, out, c))
rc, out, err, c = run(*QC, "--board", "beta")
check("question-close with --board beta is that board only", rc == 0 and out.strip() == "beta#55 closed" and went(c, "dev.invalid", DEV_TOK), (rc, out, c))
QCLOSE.clear(); ROSTER["doc"] = {}

# ---- open-records --board all: every board in one call; a board that does not answer is named, the others' answers are printed and the call still fails
def open_all():
    rc, out, err, c = run("get", "open-records", "sess-1", "--board", "all")
    try: doc = json.loads(out)
    except ValueError: doc = {}
    return rc, out, err, c, doc


def rows(doc):
    return {n: [i["id"] for i in d["items"]] for n, d in doc.get("boards", {}).items()}


rc, out, err, c, doc = open_all()
check("open-records --board all with a board that cannot be called exits 1, names it and prints the rows of the boards that answered",
      rc == 1 and "zeta-nocred" in doc.get("unreachable", []) and "zeta-nocred" not in doc.get("boards", {}) and rows(doc).get("alpha") == ["main.invalid"] and "not nothing" in doc.get("note", ""), (rc, out, err))
_real_boards = client._boards
client._boards = lambda: (lambda m, a, o: (m, a, {"beta": o["beta"]}))(*_real_boards())
BROKEN.clear()
rc, out, err, c, doc = open_all()
check("open-records --board all gives each board's answer under its name, and says which is the own one", rc == 0 and doc.get("own") == "alpha" and rows(doc) == {"alpha": ["main.invalid"], "beta": ["dev.invalid"]} and "unreachable" not in doc and "note" not in doc, (rc, out, err))
check("... asking each board at its own address with its own token", sorted((x["host"], x["auth"]) for x in c) == [("dev.invalid", "Bearer " + DEV_TOK), ("main.invalid", "Bearer " + MAIN_TOK)], c)
for status in (503, 0):
    BROKEN["dev.invalid"] = status
    rc, out, err, c, doc = open_all()
    check(f"one board answering {status}: exit 1, the other board's rows kept, the failed one unreachable and in no board's answer",
          rc == 1 and doc.get("own") == "alpha" and rows(doc) == {"alpha": ["main.invalid"]} and doc.get("unreachable") == ["beta"] and f"beta ([{status}]" in doc.get("note", ""), (rc, out, err))
    BROKEN["main.invalid"] = status
    rc, out, err, c, doc = open_all()
    check(f"every board answering {status}: the failure text alone, exit 1", rc == 1 and out.startswith(f"[{status}] board alpha:") and "board beta:" in out and '"boards"' not in out, (rc, out, err))
    BROKEN.clear()
client._boards = _real_boards

# ---- job-failed for a project of a board that does not let this machine in: filed on the own board, the project
# and the board in a header
_urlopen = client.urllib.request.urlopen
shut: dict[str, int] = {}      # host -> the status it refuses a job call with
sent: list[tuple] = []


def guarded(req, timeout=0):
    u = urllib.parse.urlsplit(req.full_url)
    if u.path == "/client/job-failed":
        hdr = {k.lower(): v for k, v in req.header_items()}
        sent.append((u.hostname, hdr.get("x-stackshot-job-elsewhere"), json.loads(req.data).get("project")))
        if u.hostname in shut:
            said = io.BytesIO(json.dumps({"error": "not open to this token"}).encode())
            raise urllib.error.HTTPError(req.full_url, shut[u.hostname], "x", {}, said)
    return _urlopen(req, timeout=timeout)


client.urllib.request.urlopen = guarded
ROSTER.update(mode="ok", only="", doc={"board": "alpha", "projects": {
    "projects/dev": {"board": "beta", "id": "prj_dev1"},
    "projects/nocred": {"board": "zeta-nocred", "id": "prj_dev2"}}})
for status in (401, 403):
    shut.clear(); shut["dev.invalid"] = status; sent.clear()
    rc, out, err, c = run("job-failed", "unit.service", "host1", "2026-12-01T00:00:00Z", "projects/dev")
    want = [("dev.invalid", None, "projects/dev"), ("main.invalid", "beta projects/dev", "-")]
    check(f"job-failed: the project's board answers {status}: filed once on the own board as `-`, both in the header",
          rc == 0 and out.strip() and sent == want and f"board beta refused [{status}]" in err, (rc, out, err, sent))
sent.clear(); shut.clear()
rc, out, err, c = run("job-failed", "unit.service", "host1", "2026-12-01T00:00:00Z", "projects/nocred")
check("job-failed: the project's board has no token on this machine: filed on the own board",
      rc == 0 and sent == [("main.invalid", "zeta-nocred projects/nocred", "-")], (rc, out, err, sent))
shut.update({"dev.invalid": 403, "main.invalid": 409}); sent.clear()
rc, out, err, c = run("job-failed", "unit.service", "host1", "2026-12-01T00:00:00Z", "projects/dev")
check("job-failed: both boards refuse: exit 1, one line with both",
      rc == 1 and not out and len(err.strip().splitlines()) == 1
      and "board beta refused [403]" in err and "refused [409]" in err, (rc, out, err))
shut.clear(); shut["dev.invalid"] = 503; sent.clear()
rc, out, err, c = run("job-failed", "unit.service", "host1", "2026-12-01T00:00:00Z", "projects/dev")
check("job-failed: a project's board that fails otherwise is not filed elsewhere",
      rc == 1 and [s[0] for s in sent] == ["dev.invalid"], (rc, err, sent))
client.urllib.request.urlopen = _urlopen

# ---- no token is ever printed
check("no token appears in anything a command printed", all(t not in "".join(printed) for t in (MAIN_TOK, DEV_TOK, PASS, BPASS, GPASS)), None)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
