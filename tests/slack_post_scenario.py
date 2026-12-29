"""Scenario test for the `slack_post` tool (service/slack_post.py, web/tools/slack_post.py). The real tool through the real server's middleware, on a scratch board, with a made-up token and a fake of Slack
on 127.0.0.1; no network outside this process, no live board.

  1  refused   anyone but the one configured agent signed in by its bearer key; a channel off the list; a list that is not exactly one direct message; no token file, or one that others can read or that is no regular file; a text too long; arguments of the wrong shape; a call past the rate limit; a send that cannot be logged first
  2  quiet     no reply, log line or record of a refusal or a failure holds anything the caller sent, or the token
  3  sent      an attempt line is in the access log before Slack is called; the text is escaped, link previews are off, the channel is the listed id, and the reply names the message
  4  failed    what Slack or the connection answers is told apart: not posted, or not known
  5  config    no tool without an agent; the settings count in the board's own file alone

    tests/run-suite slack_post          -> exit 0 / 1"""
import asyncio, contextlib, http.server, json, logging, os, pathlib, re, socket, sys, threading, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="slackpost-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH", "STACKSHOT_KEY_MARK", "STACKSHOT_KEY_SESSION"): os.environ.pop(k, None)
os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1,localhost"
TOKEN = "xoxb-made-up-9Qz7"
TOKEN_FILE = T / "slack.token"; TOKEN_FILE.write_text(TOKEN + "\n"); TOKEN_FILE.chmod(0o600)
ME, OTHER = "home-front", "home-agent"
CSE = "cse_" + "0a" * 12   # a made-up cloud session id, built in parts: the literal has the shape of a real id
toml = _instance.set_emails(_instance.apply(_instance.base_toml()), ["pat@example.org"])
for key, was, val in (("agent", '""', f'"{ME}"'), ("channels", "{}", '{ ops = "D0000000AA" }'), ("token_file", "''", f'"{TOKEN_FILE}"')):
    toml, n = re.subn(rf"(?ms)^(\[slack_post\].*?^{key} = ){re.escape(was)}", lambda m, val=val: m.group(1) + val, toml); assert n == 1, key
_env.write(tmp, toml, rulebook=False, rules=False, sessions="sala")
os.environ["STACKSHOT_FLEET_DIR"] = f"{tmp}/fleet"
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text('{"pages": {}}')
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="scratch", FASTMCP_HOME=str(T / "fastmcp"))

import fastmcp.server.dependencies as _dep
from fastmcp import Client
from stackshot.core import config as _cfg, frontdoor_identity as ident
from stackshot.service import agent_keys as ak, agent_key_store as ks, member_scope as _scope, slack_post, tool_access
from stackshot.web.tools import slack_post as tool_module
from stackshot.web import server as _server, middleware as _mw

ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

RECORDS = []
class Keep(logging.Handler):
    def emit(self, record): RECORDS.append(self.format(record))
for logger in ("", "fastmcp", "mcp"): logging.getLogger(logger).addHandler(Keep())

# ---- the fake of Slack
SEEN = []
ANSWER = {"status": 200, "body": None, "sleep": 0.0}
class Fake(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        SEEN.append({"path": self.path, "auth": self.headers["Authorization"], "body": json.loads(raw), "log": lines()})
        time.sleep(ANSWER["sleep"])
        out = ANSWER["body"] if ANSWER["body"] is not None else json.dumps({"ok": True, "ts": "1700000000.000100"})
        with contextlib.suppress(OSError):
            self.send_response(ANSWER["status"])
            if ANSWER["status"] in (301, 302, 307): self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/elsewhere")
            self.end_headers(); self.wfile.write(out.encode())
    def log_message(self, *a): pass

fake = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake); fake.daemon_threads = True
threading.Thread(target=fake.serve_forever, daemon=True).start()
slack_post.URL = f"http://127.0.0.1:{fake.server_port}/api/chat.postMessage"

ks.board_name = lambda: "main"
_cfg.CFG["agent_keys"] = {"mode": "enforce"}
ak.load_world = lambda: ak.World(board="main", board_of={ME: "main", OTHER: "main"}.get, is_person=lambda w: False)
mcp = _server.mcp

def claims_of(c): _dep.get_access_token = lambda: types.SimpleNamespace(claims=c, client_id="test", scopes=[])
def as_key(agent, mark=ks.VM_HELD):
    key = ks.issue(agent, mark=mark); claims_of({"via": ident.KEY_VIA, **ak.sign_in(key).__dict__}); return key
def as_member(): claims_of({"email": "pat@example.org", "via": "google"})
def call(args, name="slack_post"):
    """(refused or failed, the text of the reply or of the error)"""
    try:
        r = asyncio.run(mcp.call_tool(name, args))
    except Exception as e:  # noqa: BLE001
        return True, str(e)
    return bool(r.is_error), "".join(getattr(c, "text", "") for c in r.content)

def files_text():
    out = ""
    for f in (T / "state").rglob("*"):
        if f.is_file() and f.name not in (ks.FILE,): out += f.read_text(encoding="utf-8", errors="replace")
    return out
def everything(): return files_text() + ERR.read_text(errors="replace") + "\n".join(RECORDS)
def lines(): return [r for f in sorted((T / "state/access").glob("*.jsonl")) for r in map(json.loads, f.read_text().splitlines()) if r["event"] == slack_post.EVENT]
def reset(): slack_post._SENT.clear(); ANSWER.update(status=200, body=None, sleep=0.0)

# every byte of stderr and every log record of the calls, for the "quiet" checks
ERR = T / "stderr.log"; SAVED = os.dup(2); err_fd = os.open(ERR, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600); os.dup2(err_fd, 2); os.close(err_fd)
try:
    KEY = as_key(ME)
    listed = {t.name: t for t in asyncio.run(mcp.list_tools(run_middleware=False))}
    check("the tool is listed when an agent is set", "slack_post" in listed, sorted(listed))
    p = listed["slack_post"].parameters
    check("it takes channel, text and thread_ts, the first two required", sorted(p["properties"]) == ["channel", "text", "thread_ts"] and sorted(p["required"]) == ["channel", "text"], p)
    check("it counts as a write", tool_access.is_write("slack_post", {}))

    S = "hushword"      # what a caller sends; it must reach Slack and nothing else

    def refused(label, args, want, reason):
        reset(); n, k = len(SEEN), len(lines())
        bad, text = call(args)
        check(f"refused: {label}", bad and text.startswith("Refused:") and want in text, text)
        check(f"refused: {label}: nothing is sent", len(SEEN) == n, SEEN[n:])
        check(f"refused: {label}: quotes no input", S not in text and TOKEN not in text, text)
        got = lines()[k:]
        check(f"refused: {label}: one record", [(r["outcome"], r["reason"]) for r in got] == [("refused", reason)], got)

    GOOD = {"channel": "ops", "text": f"{S} hello"}

    # ---- 1 who
    as_key(OTHER)
    refused("another agent's key", GOOD, "may not post", "caller")
    bad, text = call(GOOD)
    check("another agent is not told the channels", "ops" not in text, text)
    as_member()
    refused("a signed-in member", GOOD, "may not post", "caller")
    real_headers = _mw.get_http_headers
    _mw.get_http_headers = lambda include=None: {ak.HEADER: KEY}
    try:
        refused("the right key in the header of another sign-in", GOOD, "may not post", "caller")
        reset(); bad, text = call({**GOOD, "sender": ME})
        check("refused: naming the agent as sender does nothing", bad and len(SEEN) == 0, text)
    finally:
        _mw.get_http_headers = real_headers
    KEY = as_key(ME)
    _cfg.CFG["agent_keys"] = {"mode": "off"}
    claims_of({})
    bad, text = call(GOOD)
    check("refused: with agent keys off there is no caller", bad and not SEEN, text)
    _cfg.CFG["agent_keys"] = {"mode": "enforce"}
    KEY = as_key(ME)

    # ---- 1 what
    refused("a channel off the list", {"channel": f"{S}-room", "text": f"{S}"}, "ops", "channel")
    refused("a channel id in place of its name", {"channel": "D0000000AA", "text": S}, "not on the list", "channel")
    refused("an empty text", {"channel": "ops", "text": "  "}, "empty", "text")
    refused("a text too long", {"channel": "ops", "text": S * 600}, str(slack_post.MAX_CHARS), "too-long")
    refused("a thread_ts that is none", {"channel": "ops", "text": S, "thread_ts": S}, "thread_ts", "thread")

    TOKEN_FILE.rename(T / "away")
    refused("no token file", GOOD, "off on this server", "off")
    TOKEN_FILE.write_text("  \n"); TOKEN_FILE.chmod(0o600)
    refused("an empty token file", GOOD, "off on this server", "off")
    TOKEN_FILE.write_text(f"{TOKEN}\nX-Other: {S}\n")
    refused("a token file of more than one word", GOOD, "off on this server", "not-a-bot-token")
    for label, other in (("another service's token", "made-up-other-service-7Kd2"), ("a Slack user token", "xoxp-made-up-7Kd2"), ("a token with a word before it", "key=xoxb-made-up-7Kd2"),
                         ("the prefix alone", "xoxb-"), ("a token file that is not text", "xoxb-made-up-\u00e97Kd2")):
        TOKEN_FILE.write_text(other + "\n", encoding="utf-8")
        refused(label, GOOD, "off on this server", "not-a-bot-token")
        check(f"quiet: {label} is in no log or record", "7Kd2" not in everything())
    TOKEN_FILE.unlink(); (T / "away").rename(TOKEN_FILE)
    for mode in (0o640, 0o604, 0o620, 0o644):
        TOKEN_FILE.chmod(mode)
        refused(f"a token file of mode {mode:04o}", GOOD, "off on this server", "open-mode")
    TOKEN_FILE.chmod(0o600)
    reset(); bad, text = call(GOOD)
    check("a token file of mode 0600 is used", not bad, text)
    TOKEN_FILE.rename(T / "away")
    TOKEN_FILE.mkdir(mode=0o700)
    refused("a directory for a token file", GOOD, "off on this server", "not-a-file")
    TOKEN_FILE.rmdir()
    os.mkfifo(TOKEN_FILE, 0o600)
    def release():      # a reader that waits for a writer gets an end of file, so the check fails and does not hang
        with contextlib.suppress(OSError): os.close(os.open(TOKEN_FILE, os.O_WRONLY | os.O_NONBLOCK))
    later = threading.Timer(5, release); later.start()
    refused("a FIFO for a token file", GOOD, "off on this server", "not-a-file")
    later.cancel(); later.join()
    TOKEN_FILE.unlink(); (T / "away").rename(TOKEN_FILE)

    # ---- 1 shape: the argument-type errors, which the schema check would quote
    for label, args in (("a number for text", {"channel": "ops", "text": 90210}), ("a list for text", {"channel": "ops", "text": [S]}), ("an object for channel", {"channel": {S: S}, "text": S}),
                        ("no channel", {"text": S}), ("no text", {"channel": S}), ("no arguments", {}), ("null thread_ts", {"channel": "ops", "text": S, "thread_ts": None}),
                        ("an argument it does not take", {"channel": "ops", "text": S, S: S}), ("a sender", {"channel": "ops", "text": S, "sender": S}), ("an item id", {"channel": "ops", "text": S, "item_id": S})):
        refused(label, args, "slack_post takes", "arguments")

    async def over_protocol(args):
        async with Client(mcp) as c:
            r = await c.call_tool_mcp("slack_post", args)
            return r.is_error, "".join(getattr(x, "text", "") for x in r.content)
    for label, args in (("a list for text", {"channel": "ops", "text": [S]}), ("a number for channel", {"channel": 5, "text": S})):
        reset(); bad, text = asyncio.run(over_protocol(args))
        check(f"over the protocol: {label} is refused without the input", bad and "slack_post takes" in text and S not in text, text)

    # ---- 3 sent
    reset(); n = len(SEEN); k = len(lines())
    bad, text = call({"channel": "ops", "text": f"{S} <!channel> a&b <https://example.org|x>"})
    check("sent: the reply names the channel and the message", not bad and "posted to ops" in text and "1700000000.000100" in text, text)
    check("sent: one request", len(SEEN) == n + 1, SEEN[n:])
    got = SEEN[-1]
    check("sent: the token goes as the bearer", got["auth"] == f"Bearer {TOKEN}")
    check("sent: to the listed id, previews off, no thread", got["body"] == {"channel": "D0000000AA", "text": f"{S} &lt;!channel&gt; a&amp;b &lt;https://example.org|x&gt;", "unfurl_links": False, "unfurl_media": False}, got["body"])
    attempt = ("attempt", ME, "", {"channel": "ops"})
    said = lambda rs: [(r["outcome"], r["actor"], r["reason"], r["detail"]) for r in rs]
    check("sent: the attempt is in the log when Slack is called", said(got["log"][k:]) == [attempt], got["log"][k:])
    check("sent: the attempt, then the outcome, with the channel's name", said(lines()[k:]) == [attempt, ("ok", ME, "", {"channel": "ops"})], lines()[k:])
    bad, text = call({"channel": "ops", "text": "in a thread", "thread_ts": "1700000000.000100"})
    check("sent: a reply in a thread", not bad and SEEN[-1]["body"]["thread_ts"] == "1700000000.000100" and SEEN[-1]["body"]["channel"] == "D0000000AA", text)
    text_of_refusal = call({"channel": "ops", "text": f"see {CSE} and https://github.com/other/repo"})
    check("sent: a text that names a session or a repository is only text", not text_of_refusal[0], text_of_refusal)
    # an agent held to what is its member's (both agents of a member's VM are): the tool is open to it, and a link in a message is not judged as a source of the board
    real_restricted, real_kind = _scope.restricted, _cfg.board_kind
    _scope.restricted, _cfg.board_kind = (lambda who: True), (lambda *a: "shared")
    try:
        bad, text = call({"channel": "ops", "text": f"see {CSE} and https://github.com/other/repo"})
        check("sent: a member's agent, with a session and a repository named in the text", not bad, text)
    finally:
        _scope.restricted, _cfg.board_kind = real_restricted, real_kind
    as_key(ME, mark=ks.ORDINARY)
    reset(); bad, text = call(GOOD); check("sent: an ordinary key of the same agent", not bad, text)
    as_key(ME)

    # ---- 1 rate
    reset()
    for i in range(slack_post.RATE):
        bad, text = call(GOOD)
        check(f"rate: send {i + 1} goes", not bad, text)
    n = len(SEEN); bad, text = call(GOOD)
    check("rate: the next is refused and not sent", bad and text.startswith("Refused:") and len(SEEN) == n and S not in text, text)
    check("rate: recorded", (lines()[-1]["outcome"], lines()[-1]["reason"]) == ("refused", "rate"), lines()[-1])
    slack_post._SENT[0] -= slack_post.WINDOW
    bad, text = call(GOOD); check("rate: a send frees up as the window passes", not bad, text)

    # ---- 4 failed
    def outcome(label, want_head, want, reason, **answer):
        reset(); ANSWER.update(answer); n, k = len(SEEN), len(lines())
        bad, text = call(GOOD)
        check(f"{label}: told apart", bad and text.startswith(want_head) and want in text, text)
        check(f"{label}: one try, quoting nothing", len(SEEN) - n <= 1 and S not in text and TOKEN not in text, text)
        check(f"{label}: recorded", [(r["outcome"], r["reason"]) for r in lines()[k:]] == [("attempt", ""), (want_head[:-1].lower(), reason)], lines()[k:])

    outcome("Slack says no", "Failed:", "not_in_channel", "not_in_channel", body=json.dumps({"ok": False, "error": "not_in_channel"}))
    outcome("an error that is no code", "Failed:", "error", "error", body=json.dumps({"ok": False, "error": f"{S} {TOKEN}"}))
    outcome("too many calls", "Failed:", "http_429", "http_429", status=429, body="")
    outcome("a server error", "Unknown:", "may have posted", "http_503", status=503, body="")
    outcome("an answer that is no JSON", "Unknown:", "may have posted", "no_answer", body="<html>")
    outcome("a redirect", "Failed:", "http_302", "http_302", status=302, body="")
    check("a redirect is not followed with the token", all(r["path"] == "/api/chat.postMessage" for r in SEEN), [r["path"] for r in SEEN])
    slack_post.TIMEOUT, was = 0.3, slack_post.TIMEOUT
    outcome("no answer in time", "Unknown:", "may have posted", "no_answer", sleep=1.0)
    slack_post.TIMEOUT = was
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); free = s.getsockname()[1]
    real_url, slack_post.URL = slack_post.URL, f"http://127.0.0.1:{free}/api/chat.postMessage"
    outcome("nothing listens", "Failed:", "not_reached", "not_reached")
    slack_post.URL = real_url

    # ---- a send that dies: the attempt line is what is left
    def dies(*a): raise RuntimeError("made-up death")
    reset(); k = len(lines()); real_send, slack_post._send = slack_post._send, dies
    try:
        bad, text = call(GOOD)
    finally:
        slack_post._send = real_send
    check("a send that dies: the call fails", bad and S not in text and TOKEN not in text, text)
    check("a send that dies: the attempt line stays", said(lines()[k:]) == [attempt], lines()[k:])

    # ---- 1 no log, no send: a file where the log's folder goes makes every write of a line fail
    reset(); n = len(SEEN); folder = T / "state/access"; folder.rename(T / "access-away")
    try:
        folder.write_text("")
        bad, text = call(GOOD)
    finally:
        folder.unlink(missing_ok=True); (T / "access-away").rename(folder)
    check("no log: refused", bad and text.startswith("Refused:") and "access log" in text and S not in text and TOKEN not in text, text)
    check("no log: nothing is sent", len(SEEN) == n, SEEN[n:])

    # ---- 2 quiet, over the whole run
    reset()
    log = everything()
    check("quiet: the run wrote refusal lines", "refused: slack_post" in log)
    check("quiet: nothing the caller sent is in a log or a record", S not in log, [l for l in log.splitlines() if S in l][:5])
    check("quiet: the token is in no log or record", TOKEN not in log, [l for l in log.splitlines() if TOKEN in l][:5])

    # ---- 5 config
    class Fake_mcp:
        def __init__(self): self.names = []
        def tool(self, name, **kw): self.names.append(name); return lambda f: f
    was = dict(_cfg.CFG["slack_post"])
    _cfg.CFG["slack_post"] = {**was, "agent": ""}
    none = Fake_mcp(); tool_module.register(none)
    check("config: no agent, no tool", none.names == [], none.names)
    refused("the agent taken out while the server runs", GOOD, "off on this server", "off")
    # only one direct message: anything else leaves posting off, at start and at each call
    DM = "D0000000AA"
    for label, table, reason in (("no entry", {}, "no-channel"), ("not a table", "ops", "no-channel"),
                                 ("two direct messages", {"ops": DM, "news": "D0000000BB"}, "not-one-channel"),
                                 ("a direct message and a malformed entry", {"ops": DM, "news": 7}, "not-one-channel"),
                                 ("a channel", {"ops": "C0000000AA"}, "not-a-direct-message"), ("a private group", {"ops": "G0000000AA"}, "not-a-direct-message"),
                                 ("a channel's name", {"ops": "#general"}, "not-a-direct-message"), ("no string", {"ops": 7}, "not-a-direct-message")):
        _cfg.CFG["slack_post"] = {**was, "channels": table}
        refused(f"channels holds {label}", GOOD, "off on this server: ", reason)
        check(f"channels holds {label}: the reply names no id", not re.search(r"[CDG]0000000", call(GOOD)[1]))
        reset(); k, r = len(lines()), len(RECORDS)
        start = Fake_mcp(); tool_module.register(start)
        check(f"channels holds {label}: said at start in the access log", [(x["outcome"], x["reason"]) for x in lines()[k:]] == [("refused", reason)], lines()[k:])
        check(f"channels holds {label}: said at start in the server's log", any("posting is off" in x for x in RECORDS[r:]), RECORDS[r:])
    _cfg.CFG["slack_post"] = was
    k = len(lines()); tool_module.register(Fake_mcp())
    check("config: one direct message, nothing said at start", lines()[k:] == [], lines()[k:])
    check("config: the settings count in the board's own file alone", "slack_post" in _cfg.BOARD_FILE_ONLY)
finally:
    fake.shutdown(); fake.server_close()
    os.dup2(SAVED, 2); os.close(SAVED)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
