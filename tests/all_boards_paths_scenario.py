"""Guard test: every client verb that reads or writes a board's inbox or hold state says whether it asks every board of the machine or the own board only, and why.

The rule: a check, wake or delivery path that looks at one board only misses a line that waits on another (a sleeping session with a line on the second board is never woken). So a client verb of the inbox/hold family
is `all-boards` (it takes `--board all`, or asks every board itself) or `own-board-by-design` with a one-line reason. The family is found in stackshot/fleet/client.py itself: every quoted verb `inbox-...`, the hook
verb `drain` and `agent-state` (the snapshot the audit reads). A verb added to client.py that is not in PATHS fails this test, so it cannot go in without that choice being made.

    tests/run-suite all_boards_paths        -> exit 0 / 1"""
import ast, os, re, sys
from _import_graph import literals, parse

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


ALL, OWN = "all-boards", "own-board-by-design"
PATHS = {      # verb -> (kind of call, mark, reason)
    "inbox-waiting": ("get", ALL, "the wake check: a line on any board must wake a sleeper"),
    "inbox-holds": ("get", ALL, "a tool that frees keys no ledger row accounts for must see the holds of every board"),
    "holds": ("get", ALL, "the audit of parked items must list the items parked on any board (`holds` is also the short form of `get holds`)"),
    "inbox-hold": ("post", ALL, "a pane relaunch holds the session's inbox on every board a line can wait on"),
    "inbox-release": ("post", ALL, "the release lifts what the hold made, on every board"),
    "agent-state": ("post", ALL, "the fleet's busy/idle snapshot is every board's audit input: a board that gets none reads every mover as unknown"),
    "open-records": ("get", ALL, "a stop guard judges every item the session holds: a board left out is an item it never sees"),
    "drain": ("hook", ALL, "the session's own hook drains the own board, and each other board only when a line waits there for it, and confirms each to its board"),
}
FAMILY = re.compile(r"inbox-[a-z-]+|drain|holds|agent-state|open-records")


def family(tree) -> set[str]:
    """The inbox/hold verbs the code of a client.py names."""
    return {s for s in literals(tree) if FAMILY.fullmatch(s)}


found = family(parse("stackshot/fleet/client.py"))
check("the scan finds the known verbs in client.py", set(PATHS) <= found, sorted(found))
check("every inbox/hold verb of client.py is in PATHS (add it, marked all-boards or own-board-by-design, with its reason)", found <= set(PATHS), sorted(found - set(PATHS)))
check("the scan notices a verb added to the source", family(ast.parse('READS = ("inbox-new-thing",)')) - found == {"inbox-new-thing"})
check("every row has a call kind, a known mark and a reason", all(k in ("get", "post", "hook") and m in (ALL, OWN) and len(r.strip()) > 10 and "\n" not in r for k, m, r in PATHS.values()), PATHS)

from stackshot.fleet import client
for verb, (kind, mark, _reason) in PATHS.items():
    flagged = (kind, verb) in client.ALL_BOARD_CALLS
    if kind == "hook": check(f"{verb}: a hook verb takes no flag and asks every board itself", mark == ALL and verb in client.NO_BOARD_FLAG and hasattr(client, "_drain_boards"), verb)
    elif mark == ALL: check(f"{verb}: marked all-boards, so `--board all` is taken", flagged, verb)
    else: check(f"{verb}: marked own-board-by-design, so `--board all` is not taken", not flagged, verb)
# the `held` post (the UserPromptSubmit hook) and the `ack` post are not verbs of the command line: the hook asks every board itself (client.held_all), and an ack goes to the board its line came from
check("held: the hook's held read asks every board and the nag hook uses it", hasattr(client, "held_all"))      # the nag hook's call of it is run by held_scenario 7i2
check("`--board all` is taken by exactly the get/post verbs marked all-boards", {v for k, v in client.ALL_BOARD_CALLS} == {v for v, (k, m, _) in PATHS.items() if k != "hook" and m == ALL}, client.ALL_BOARD_CALLS)

# ---- `ack`: drive the real drain over two boards (only urlopen is fake, in a process of its own so the scratch config is the one it reads): a line on the second board is acknowledged to that board's address and token, never to the own board
import contextlib, io, json, pathlib, urllib.parse, subprocess
sys.path.insert(0, SCR)
import _scratch
DRIVER = r"""
import contextlib, io, json, os, sys, urllib.parse
sys.path.insert(0, sys.argv[1])
from stackshot.fleet import client
seen = []
class R:
    status = 200
    def __init__(self, b): self._b = b.encode()
    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False
def urlopen(req, timeout=0):
    u = urllib.parse.urlsplit(req.full_url); hdr = {k.lower(): v for k, v in req.header_items()}
    body = json.loads(req.data) if req.data else None
    seen.append([u.hostname, u.path, hdr.get("authorization", ""), body])
    beta = u.hostname.startswith("beta")
    if u.path == "/client/inbox-waiting": return R(json.dumps({"keys": [], "hub": 0, "msg": 1 if beta else 0, "waiting": beta, "held": {}}))
    if u.path == "/client/drain": return R(json.dumps({"deliveries": [{"text": "line", "ids": ["b-line-1"]}] if beta else []}))
    return R("{}")
client.urllib.request.urlopen = urlopen
sys.stdin = io.StringIO(json.dumps({"session_id": "11111111-2222-4333-8444-555555555555"}))
with contextlib.redirect_stdout(io.StringIO()): client.hook("drain")
print(json.dumps(seen))
"""
_dir = _scratch.mkdtemp(prefix="allboardsack-")      # locked while it runs, removed when the run ends (pass or fail)
if True:
    T = pathlib.Path(_dir); (T / "main-secrets").mkdir(); (T / "main-secrets/client.token").write_text("alpha-token-0123456789\n"); (T / "registry").mkdir()
    (T / "stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/main-secrets"\n[client]\nurl = "http://alpha.invalid:1"\n[instance]\nboard_url = "https://board.invalid/alpha"\n[board_create]\nboards_dir = "{T}/boards"\n')
    (T / "boards/beta/puller").mkdir(parents=True); (T / "boards/beta/secrets").mkdir(); (T / "boards/beta/secrets/client.token").write_text("beta-token-0123456789\n")
    (T / "boards/beta/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/beta/secrets"\n[client]\nurl = "http://beta.invalid:1"\n')
    env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG")}
    env.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_CLI_REGISTRY=str(T / "registry"))
    r = subprocess.run([sys.executable, "-c", DRIVER, STACK], env=env, capture_output=True, text=True, timeout=120)
    try: seen = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception: seen = []; print(r.stdout[-300:], r.stderr[-600:])
    acks = [[h, a, b] for h, p, a, b in seen if p == "/client/ack"]
    check("ack: the drain reached both boards (the drive ran)", {h for h, *_ in seen} == {"alpha.invalid", "beta.invalid"}, [(h, p, b) for h, p, _a, b in seen])
    check("ack: a line drained from the second board is acknowledged once, to that board's address with that board's token", acks == [["beta.invalid", "Bearer beta-token-0123456789", {"delivered": ["b-line-1"], "failed": []}]], [(h, p) for h, p, *_ in seen])
    check("ack: nothing is acknowledged to the own board for a line it never handed out", not [1 for h, _a, _b in acks if h.startswith("alpha")], acks)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
