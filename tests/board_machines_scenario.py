"""Scenario test: one server, several agents' machines, one per board ([agents_box.boards.<board_name>] in the instance config; core/agentbox.py).

One instance of made-up people behind one members file, and a fake ssh (tests/_fake_ssh.py) for each of four machines: the owner's (the top-level [agents_box]) and one each for the boards barn, mill and den.
den is a board the owner shares. Each board runs in a process of its own with the same agent name on every board and every machine, and sends what goes to an agents' machine: a Slack post, a model call,
a spawn request, the session list and a transcript lookup, plus a line for a pane in the server's own registry. Pass: each board's words arrive on its own machine and on no other, it reads that machine
alone, and no line of a board with a machine of its own reaches the server's pane. Two more boards have an entry that names no usable machine (the owner's host, a loopback name): they make no call
and nothing runs on the server in its place.

Then the pullers: the four boards with a machine are served over HTTP, each machine runs the real puller.py with a member's token of its own board, and the same session name and id live on every
machine. Pass: each machine's session is handed its own board's message and no other; a machine's token is refused by every other board's server.

Last, the agent state (`POST /client/agent-state`): barn's entry names its machine's token with `client`, mill's names none. Pass: barn stores that member token's push and no other, so the owner's push does not
replace it; another member token keeps its 403; neither server reads the other's token; barn reads no `[agent_state] shared_path`; every stored and refused push is logged with no token in the line; mill,
with no `client`, refuses a member's token, stores any other and reads shared_path.

    tests/run-suite board_machines        -> exit 0 / 1"""
import hashlib, json, os, pathlib, re, socket, subprocess, sys, threading, time, urllib.error, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _fake_ssh, _env

CHILD = len(sys.argv) > 1 and sys.argv[1] == "--board"
AGENT, PANE = "falcon-build", "heron-ops"
SID = "00000000-0000-4000-8000-000000000001"
MACHINES = ("owner", "barn", "mill", "den")
BOARDS = {"main": "ada", "barn": "pia", "mill": "noa", "den": "ada", "twin": "ada", "loop": "noa"}      # board -> the person its items wait on
MEMBERS = {"ada": ["main", "den", "twin"], "pia": ["den", "barn"], "noa": ["mill", "loop"]}
HOME_OF = {"main": "owner", "barn": "barn", "mill": "mill", "den": "den"}      # board -> the machine its agents run on
CLOSED = ("twin", "loop")


def host_of(machine):
    return f"{machine}.example.invalid"


def word(board):
    return f"WORDSOF{board.upper()}"


fails = []


def check(name, cond, got=None):
    if not cond:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


ENTRIES = f"""
[agents_box.boards.barn]
client = "barn-box"
ssh = "{host_of('barn')}"
ssh_options = ["-i", "barn-key"]
control_persist = 0

[agents_box.boards.mill]
ssh = "{host_of('mill')}"

[agents_box.boards.den]
ssh = "{host_of('den')}"
control_persist = 0

[agents_box.boards.twin]
ssh = "falcon@{host_of('owner')}"
ssh_options = ["-p", "2200", "-i", "other-key"]

[agents_box.boards.loop]
ssh = "localhost"
"""


def make_config(root, name):
    d = root / name; now = time.time()
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", d), ("store", d / "store"), ("markdown", d / "board.md"), ("brain", d / "brain"), ("state", d / "state"), ("secrets", d / "secrets"),
                     ("project_touch", d / "touch"), ("rules", d / "RULES.md")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    toml = _instance._set(toml, "client", "session_links", '"~/sala-store"')
    for pat, rep in ((r"(?m)^git = true", "git = false"), (r"(?m)^latest_lookups = true", "latest_lookups = false"), (r"(?m)^panel = true", "panel = false"),
                     (r'(?m)^slack_command = ""', 'slack_command = "post-slack"'), (r'(?m)^command = \["claude"\]', 'command = ["model-cli"]')):
        toml, n = re.subn(pat, rep, toml, count=1); assert n == 1, pat
    toml = _instance._set(toml, "router", "login_shell", "false")
    toml = _instance._set(toml, "agent_state", "shared_path", f'"{root / "shared.json"}"')
    toml = _instance._set(toml, "autospawn", "enabled", "true")
    toml = _instance._set(toml, "autospawn", "sala", '"sala"')
    if name == "main":      # the other boards take the main one's
        for key, val in (("ssh", f'"{host_of("owner")}"'), ("ssh_options", '["-p", "2200"]'), ("control_persist", "0")):
            toml = _instance._set(toml, "agents_box", key, val)
        toml += ENTRIES
    else:
        toml += f'\n[web]\npath_prefix = "{name}"\n'
    toml += f'\n[behind_frontdoor]\nmembers_file = "{root / "members.json"}"\nboard_name = "{name}"\nidentity_secret_file = "{d / "secrets/identity"}"\n'
    for sub in ("store/a", "fleet/a", "state", "secrets", "brain/projects", "touch"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "secrets/identity").write_text("x" * 48); (d / "secrets/identity").chmod(0o600)
    (d / "stackshot.toml").write_text(toml, encoding="utf-8")
    (d / "RULES.md").write_text("# rules\n\n- a rule.\n", encoding="utf-8")
    (d / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (d / "fleet/a/sessions.json").write_text(json.dumps({SID: {"name": AGENT, "machine": "a", "seen": now}}))
    (d / "store/next-id").write_text("40"); (d / "store/anchors.json").write_text("{}")


def make_machine(home, machine):
    """One machine: a fleet tool, a model CLI and a Slack script that write down what they are sent, and a transcript with the machine's own words."""
    got = home / "got.log"
    row = json.dumps({"sessions": [{"name": AGENT, "uuid": SID, "state": "running", "note": f"ONMACHINE{machine}"}]})
    for name, body in (("sala", f"#!/bin/sh\necho \"$*\" >> {got}\ncase \"$1\" in sessions) echo '{row}';; *) echo '{{\"name\": \"eng-1\"}}';; esac\n"),
                       ("model-cli", f"#!/bin/sh\ncat >> {got}\necho '{{\"result\": \"[]\", \"usage\": {{}}}}'\n"),
                       ("post-slack", f"#!/bin/sh\ncat >> {got}\necho >> {got}\n")):
        p = home / ".local/bin" / name
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body); p.chmod(0o755)
    p = home / f".claude/projects/-srv-demo-{machine}/{SID}.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps({"type": "user"}) + "\n")


def make_dispatch(root):
    """One `ssh` for all machines: it hands the call to the machine its host names, and notes every call. → (the folder to put on PATH, {machine: FakeSsh}, the log)."""
    boxes = {m: _fake_ssh.FakeSsh(root / "m" / m) for m in MACHINES}
    table = {host_of(m): str(b.bin / "ssh") for m, b in boxes.items()}
    log, bin_ = root / "ssh.log", root / "bin"
    bin_.mkdir()
    (bin_ / "ssh").write_text(f"""#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
with open({str(log)!r}, "a") as f:
    f.write(json.dumps(args) + "\\n")
to = {table!r}.get(args[-2].rsplit("@", 1)[-1])
if to is None:
    sys.exit(255)
os.execv(to, [to, *args])
""", encoding="utf-8")
    (bin_ / "ssh").chmod(0o755)
    for m, b in boxes.items():
        make_machine(b.home, m)
    return bin_, boxes, log


def make_server(home, short):
    """A live pane in the server's own registry, and local stand-ins of the fleet tool, the model CLI and the Slack script that note a run on the server itself. → the lines the pane got."""
    got, path = [], str(short / "pane.sock")
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(path); sock.listen(8)

    def serve():
        while True:
            conn, _ = sock.accept()
            with conn, conn.makefile("r", encoding="utf-8") as f:
                got.append(f.read())

    threading.Thread(target=serve, daemon=True).start()
    p = home / ".claude/sessions/2.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"pid": os.getpid(), "name": PANE, "sessionId": "00000000-0000-4000-8000-000000000002", "messagingSocketPath": path}))
    return got


# ------------------------------------------------------------------------------------------------ one board, in a process of its own
def board(name, d, short):
    os.environ.update(STACKSHOT_CONFIG=f"{d}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{d}/fleet")
    for k in ("STACKSHOT_URL", "STACKSHOT_SALA", "STACKSHOT_READ_ONLY"):
        os.environ.pop(k, None)
    from stackshot import paths as _paths
    from stackshot.core import agentbox as ab, config as _cfg
    from stackshot.anchors import anchors as anc
    from stackshot.model import said
    from stackshot.router import router
    from stackshot.service import autospawn, foryou_slack
    _env.no_publish()
    out = {"withheld": ab.withheld()}
    from stackshot.service import agent_state
    out["shared"] = agent_state.load_shared() is not None

    def tried(probe):
        ab._SPECS.clear(); ab._GLOB.clear(); ab._DOWN[0] = 0.0
        try:
            return probe()
        except Exception as e:  # noqa: BLE001
            return f"raised {type(e).__name__}"

    out["slack"] = tried(lambda: foryou_slack._for_you_slack_post(word(name)))
    out["model"] = tried(lambda: router.run_call(word(name))["status"])
    out["spawn"] = tried(lambda: autospawn.ask_sala("a12", "projects/shed", AGENT, name)[0])
    out["sessions"] = tried(lambda: [x.get("note") for x in anc.sala_rows() or []])
    out["transcript"] = tried(lambda: str(said.locate(SID, ["~/.claude/projects"]) or ""))
    p = subprocess.run([sys.executable, _paths.program("fleet", "push"), "--from", "ada", PANE, word(name)], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "ANCHOR_PUSH_SOURCE": "msg", "ANCHOR_PUSH_MODE": "local", "PUSH_INBOX_WAIT": "0"})
    out["push"] = [p.returncode, p.stdout.strip()]
    if name not in CLOSED:      # the shared connection's socket, with reuse on (the command line only: nothing is started)
        _cfg.CFG["agents_box"].update(control_persist=60, control_dir=short)
        out["argv"] = tried(lambda: ab.argv(["true"]))
    print("RESULT " + json.dumps(out, default=str), flush=True)


def serve(d, port):
    os.environ.update(STACKSHOT_CONFIG=f"{d}/stackshot.toml", STACKSHOT_AUTH="off")      # the view the server writes from its own pullers, as in a real install
    for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_SALA", "STACKSHOT_READ_ONLY"):
        os.environ.pop(k, None)
    from stackshot.web import server
    _env.no_publish()
    server.mcp.run(transport="http", host="127.0.0.1", port=int(port), show_banner=False)


if CHILD:
    board(*sys.argv[2:5])
    sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "--serve":
    serve(*sys.argv[2:4])
    sys.exit(0)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_puller(machine, short):
    """What a machine holds for its puller: a live session (the same name and id on every machine) with a socket that writes down what it is handed, and a token. -> (the lines it got, the token)."""
    home = root / "pull" / machine
    got, path, tok = [], str(short / f"{machine}.sock"), f"token-of-{machine}-" + machine[0] * 32
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(path); sock.listen(8)

    def take():
        while True:
            conn, _ = sock.accept()
            with conn, conn.makefile("r", encoding="utf-8") as f:
                got.append(f.read())

    threading.Thread(target=take, daemon=True).start()
    (home / ".claude/sessions").mkdir(parents=True)
    (home / ".claude/sessions/1.json").write_text(json.dumps({"pid": os.getpid(), "name": AGENT, "sessionId": SID, "messagingSocketPath": path}))
    (home / "secrets").mkdir()
    (home / "secrets/client.token").write_text(tok + "\n")
    return got, tok


def pull(machine, board_name):
    """One poll of the real puller on `machine`, with its own token, at the server of `board_name`."""
    home = root / "pull" / machine
    cfg = home / f"{board_name}.toml"
    cfg.write_text(f'[paths]\nsecrets = "{home}/secrets"\nstore = "{home}/store"\nstate = "{home}/state"\n[client]\nurl = "http://127.0.0.1:{ports[board_name]}"\nself_update = false\n')
    env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS")}
    return subprocess.run([sys.executable, _paths.program("fleet", "puller"), "--once", "--wait", "0"], capture_output=True, text=True, timeout=120,
                          env={**env, "HOME": str(home), "STACKSHOT_CONFIG": str(cfg)})


def post_state(board_name, token, agent):
    """One `post agent-state` at the server of `board_name` -> (status, the answer's text)."""
    body = {"schema": 1, "written": time.time(), "agents": {agent: {"state": "busy", "read": True}}}
    req = urllib.request.Request(f"http://127.0.0.1:{ports[board_name]}/client/agent-state", data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def stored(board_name):
    p = root / board_name / "state/agent-state.json"
    return sorted(json.loads(p.read_text(encoding="utf-8"))["agents"]) if p.exists() else []


def agent_states(tokens, logs):
    """The writes of the two boards' machines, of another token of their member and of the owner's fleet, at the running servers of barn (`client = "barn-box"`) and mill (no `client`)."""
    st, body = post_state("barn", tokens["barn"], "from-barn")
    check("state barn: its machine's member token is stored", st == 200 and stored("barn") == ["from-barn"], (st, body, stored("barn")))
    st, body = post_state("barn", tokens["fleet"], "from-owner")
    check("state barn: the owner's push is answered ignored and replaces nothing", st == 200 and "ignored" in body and stored("barn") == ["from-barn"], (st, body, stored("barn")))
    st, body = post_state("barn", tokens["laptop"], "from-laptop")
    check("state barn: another token of the same member keeps its 403", st == 403 and stored("barn") == ["from-barn"], (st, body))
    st, body = post_state("mill", tokens["barn"], "from-barn")
    check("state mill: barn's machine token is not its own", st == 401 and stored("mill") == [], (st, body))
    st, body = post_state("mill", tokens["mill"], "from-mill")
    check("state mill, no client: a member token is refused", st == 403 and stored("mill") == [], (st, body))
    st, body = post_state("mill", tokens["fleet"], "from-owner")
    check("state mill, no client: a token with no member is stored", st == 200 and "ignored" not in body and stored("mill") == ["from-owner"], (st, body))
    text = {}
    for b in ("barn", "mill"):
        logs[b].seek(0)
        text[b] = logs[b].read()
    lines = [ln for ln in text["barn"].splitlines() if ln.startswith("agent-state: board barn:")]
    want = [("stored", "barn-box"), ("not stored", "fleet-box"), ("refused", "pia-laptop")]
    check("state barn: one line for each push, naming the machine", len(lines) == len(want) and all(w in ln and repr(m) in ln for ln, (w, m) in zip(lines, want, strict=False)), lines)
    check("state: no log holds a token", not any(t in text[b] for t in tokens.values() for b in text))
    check("state mill, no client: no line of its own", "agent-state: board" not in text["mill"], text["mill"][-900:])


def pullers():
    member = {"main": "ada", "barn": "pia", "mill": "noa", "den": "ada"}
    got, procs, logs = {}, [], {}
    tokens = {"fleet": "token-of-fleet-" + "f" * 32, "laptop": "token-of-laptop-" + "l" * 32}
    try:
        link.symlink_to(root / "main/stackshot.toml")      # the instance config and the machines' ssh again, for the servers
        os.environ["PATH"] = f"{bin_}{os.pathsep}{keep_path}"
        for b, m in HOME_OF.items():
            got[m], tok = make_puller(m, short)
            tokens[b] = tok
            clients = {f"{m}-box": (tok, member[b])}
            if b in ("barn", "mill"):      # the owner's fleet keeps a token with no member; barn's member has a second one
                clients["fleet-box"] = (tokens["fleet"], "")
            if b == "barn":
                clients["pia-laptop"] = (tokens["laptop"], member[b])
            (root / b / "secrets/clients.json").write_text(json.dumps({n: {"sha256": hashlib.sha256(t.encode()).hexdigest(), "created": "2026-01-01T00:00:00", **({"member": who} if who else {})} for n, (t, who) in clients.items()}))
            ports[b] = free_port()
            logs[b] = open(root / f"{b}.server.log", "w+", encoding="utf-8")
            procs.append(subprocess.Popen([sys.executable, os.path.abspath(__file__), "--serve", str(root / b), str(ports[b])], stdout=logs[b], stderr=subprocess.STDOUT))
        for b, p in zip(HOME_OF, procs, strict=True):
            until = time.time() + 120
            while True:
                try:
                    socket.create_connection(("127.0.0.1", ports[b]), 1).close()
                    break
                except OSError as err:
                    if p.poll() is not None or time.time() > until:
                        logs[b].seek(0)
                        raise SystemExit(f"the server of {b} did not start: {logs[b].read()[-3000:]}") from err
                    time.sleep(0.3)
        for b, m in HOME_OF.items():      # each machine's first poll registers its session with its board
            r = pull(m, b)
            check(f"puller {b}: its own machine reaches it", r.returncode == 0, r.stderr[-900:])
        for b in HOME_OF:
            r = subprocess.run([sys.executable, _paths.program("fleet", "push"), "--from", member[b], AGENT, f"PULLED{b.upper()}"], capture_output=True, text=True, timeout=60,
                               env={**{k: v for k, v in os.environ.items() if k != "STACKSHOT_FLEET_DIR"}, "STACKSHOT_CONFIG": str(root / b / "stackshot.toml"),
                                    "ANCHOR_PUSH_SOURCE": "msg", "ANCHOR_PUSH_MODE": "local", "PUSH_INBOX_WAIT": "0"})
            check(f"puller {b}: its line waits in the board's inbox", r.stdout.strip().startswith("inbox"), (r.returncode, r.stdout, r.stderr[-900:]))
        for b, m in HOME_OF.items():      # another board's server first, while its line still waits
            for other in HOME_OF:
                if other != b:
                    r = pull(m, other)
                    check(f"puller: the machine of {b} is refused by {other}", r.returncode == 2 and not got[m], (r.returncode, r.stderr[-500:], got[m]))
        for b, m in HOME_OF.items():
            r = pull(m, b)
            check(f"puller {b}: the poll delivers", r.returncode == 0, r.stderr[-900:])
        time.sleep(0.5)
        for b, m in HOME_OF.items():
            text = "".join(got[m])
            check(f"puller {b}: its machine is handed its line", f"PULLED{b.upper()}" in text, got[m])
            check(f"puller {b}: and no other board's", not any(f"PULLED{o.upper()}" in text for o in HOME_OF if o != b), got[m])
        agent_states(tokens, logs)
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                p.kill(); p.wait()
        for f in logs.values():
            f.close()
        os.environ["PATH"] = keep_path
        link.unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------------ the run
root = pathlib.Path(_scratch.mkdtemp(prefix="board-machines-"))
short = pathlib.Path(_scratch.mkdtemp(prefix="bm-", short=True))
(root / "shared.json").write_text(json.dumps({"schema": 1, "written": time.time(), "agents": {}}))
(root / "members.json").write_text(json.dumps({k: {"boards": v, "emails": [f"{k}@example.invalid"]} for k, v in MEMBERS.items()}))
for n in BOARDS:
    make_config(root, n)
assert os.environ["HOME"] == os.environ["STACKSHOT_TEST_HOME"], "the instance config is only ever written under the suite's own HOME"
link = pathlib.Path(os.path.expanduser("~/.config/stackshot/stackshot.toml"))
link.parent.mkdir(parents=True, exist_ok=True)
bin_, boxes, log = make_dispatch(root)
received = make_server(pathlib.Path.home(), short)
results, calls, lines, on, errs = {}, {}, {}, {}, {}
from stackshot import paths as _paths


def machine_log(m):
    p = boxes[m].home / "got.log"
    return p.read_text(encoding="utf-8") if p.exists() else ""


keep_path = os.environ.get("PATH", "")
try:
    link.symlink_to(root / "main/stackshot.toml")
    os.environ["PATH"] = f"{bin_}{os.pathsep}{keep_path}"
    for n in BOARDS:
        log.unlink(missing_ok=True); received.clear()
        for m in MACHINES:
            (boxes[m].home / "got.log").unlink(missing_ok=True)
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--board", n, str(root / n), str(short)], capture_output=True, text=True, timeout=600)
        line = next((ln for ln in reversed(p.stdout.splitlines()) if ln.startswith("RESULT ")), "")
        if not line:
            raise SystemExit(f"board {n} did not finish (exit {p.returncode}): {(p.stdout + p.stderr)[-3000:]}")
        results[n] = json.loads(line[7:])
        errs[n] = p.stderr
        calls[n] = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        time.sleep(0.5)      # the listener's thread has read what the last send wrote
        lines[n] = list(received)
        on[n] = {m: machine_log(m) for m in MACHINES}
finally:
    os.environ["PATH"] = keep_path
    link.unlink(missing_ok=True)

for n, mine in HOME_OF.items():
    r, got = results[n], on[n]
    check(f"{n}: every call goes to its own machine", calls[n] and {c[-2] for c in calls[n]} == {host_of(mine)}, sorted({c[-2] for c in calls[n]}))
    check(f"{n}: its words arrive there, in the Slack post and the model call", got[mine].count(word(n)) >= 2, got[mine])
    check(f"{n}: its spawn request arrives there", "op spawn --auto" in got[mine] and f"{n}#12" in got[mine], got[mine])
    check(f"{n}: nothing of it arrives on another machine", not any(got[m] for m in MACHINES if m != mine), {m: got[m][:200] for m in MACHINES if m != mine})
    check(f"{n}: it reads its own machine's sessions", r["sessions"] == [f"ONMACHINE{mine}"], r["sessions"])
    check(f"{n}: it finds its own machine's transcript", r["transcript"].endswith(f"-srv-demo-{mine}/{SID}.jsonl"), r["transcript"])
    check(f"{n}: the calls succeed", (r["slack"], r["model"], r["spawn"]) == ("", "ok", 0), r)

for n in ("barn", "mill", "den"):
    r, argv = results[n], results[n]["argv"]
    check(f"{n}: nothing of the owner's is open to it", r["withheld"], r["withheld"])
    check(f"{n}: its line reaches no pane of the server", not lines[n] and r["push"][0] == 4, (lines[n], r["push"]))
    check(f"{n}: the instance's ssh options are not inherited", "2200" not in argv, argv)
    check(f"{n}: the server's key agent is not forwarded", "ForwardAgent=no" in argv, argv)
check("shared_path: not read on the board that names its machine's token, read as before on the others",
      {n: results[n]["shared"] for n in HOME_OF} == {"main": True, "barn": False, "mill": True, "den": True}, {n: results[n]["shared"] for n in HOME_OF})
check("barn: its own ssh options are used", "barn-key" in results["barn"]["argv"], results["barn"]["argv"])
check("main: the server's pane gets its line as before", len(lines["main"]) == 1 and not results["main"]["withheld"], (lines["main"], results["main"]["push"]))
main_argv = results["main"]["argv"]
check("main: its command line is as before", "2200" in main_argv and "ForwardAgent=no" not in main_argv and f"ControlPath={short}/%C" in main_argv, main_argv)
check("a board's machine is named in the log, a refusal too, and a board with no entry logs neither",
      all("routed to its own machine" in errs[n] for n in ("barn", "mill", "den")) and all(f"refused, [agents_box.boards.{n}]" in errs[n] for n in CLOSED)
      and "agents box: board" not in errs["main"], {n: e[-300:] for n, e in errs.items()})
sockets = {n: next((a for a in results[n]["argv"] if a.startswith("ControlPath=")), "") for n in HOME_OF}
check("each board with a machine of its own has a socket name of its own", len(set(sockets.values())) == 4, sockets)

for n in CLOSED:
    r = results[n]
    check(f"{n}: an unusable entry makes no call", not calls[n], calls[n][:3])
    check(f"{n}: nothing arrives on any machine", not any(on[n].values()), on[n])
    check(f"{n}: nothing is read", (r["sessions"], r["transcript"]) == ([], ""), r)
    check(f"{n}: the calls fail", r["spawn"] == "raised BoxError" and r["model"] != "ok" and str(r["slack"]).startswith("no Slack path"), r)
    check(f"{n}: its line reaches no pane of the server", not lines[n] and r["push"][0] == 4, (lines[n], r["push"]))

def reread(name, change):
    """`name` read again in a process of its own with the instance config changed by `change`. -> (its result, its log)."""
    main = root / "main/stackshot.toml"
    was = main.read_text(encoding="utf-8")
    try:
        main.write_text(change(was), encoding="utf-8")
        link.symlink_to(main)
        os.environ["PATH"] = f"{bin_}{os.pathsep}{keep_path}"
        log.unlink(missing_ok=True)
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--board", name, str(root / name), str(short)], capture_output=True, text=True, timeout=600)
        line = next((ln for ln in reversed(p.stdout.splitlines()) if ln.startswith("RESULT ")), "RESULT {}")
        return json.loads(line[7:]), p.stderr, log.exists()
    finally:
        os.environ["PATH"] = keep_path
        link.unlink(missing_ok=True)
        main.write_text(was, encoding="utf-8")


for what, change, field in (("a numeric ssh_options in another entry", lambda t: t.replace('ssh_options = ["-i", "barn-key"]', "ssh_options = 22"), "[agents_box.boards.barn] ssh_options"),
                            ("a numeric ssh_options in the top table", lambda t: t.replace('ssh_options = ["-p", "2200"]', "ssh_options = 22"), "[agents_box] ssh_options")):
    r, err, called = reread("mill", change)
    check(f"{what}: no call, and the refusal names the field", not called and r.get("spawn") == "raised BoxError" and f"{field} is not a list" in err, (r, err[-900:]))
no_entries = lambda t: t.replace(ENTRIES, "")      # noqa: E731
r, err, called = reread("barn", lambda t: re.sub(r"(?m)^\[agents_box\].*$", lambda m: m.group(0) + "\nboards = 5", no_entries(t), count=1))
check("boards that is not a table closes a shared board, and says so", not called and r.get("spawn") == "raised BoxError" and "[agents_box] boards is not a table" in err, (r, err[-900:]))
for what, change, field in (("an entry under no board's name", lambda t: t.replace("boards.barn]", "boards.bran]"), "[agents_box.boards.bran]"),
                            ("a mistyped table name", lambda t: t.replace("boards.barn]", "board.barn]"), "[agents_box.board]")):
    r, err, called = reread("barn", change)
    check(f"{what}: the shared board's log names it", f"{field} in the instance config is read by no board" in err, err[-900:])

ports = {}
pullers()

print(f"{len(fails)} failures" if fails else "PASS", flush=True)
sys.exit(1 if fails else 0)
