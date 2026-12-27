"""Scenario test: the agents' box ([agents_box] ssh) is the instance owner's machine, and a board he is not a member of never reaches it (core/agentbox.py `withheld`).

One instance of made-up people behind one members file, a fake ssh (tests/_fake_ssh.py) that records every call and plays the agents' box, and four boards, each in a process of its own:

  main   the owner's board (his alone)
  den    a board he shares with a member
  barn   a member's board (he is not on it)
  solo   a board of its own, behind no front door, with its own [agents_box]

The boards' agents have the same names on every board (and on the box), so anything read from the box for barn would answer with the owner's session. Each board runs full minute rounds, opens its pages
and then asks every path that reads or runs something on the box, and the reads of an `ssh` entry of [released.repos] (the instance config's, which den and barn inherit). Pass: barn makes no ssh call and gets nothing of the box
or of that checkout; the three others call both as before and get their answers.

Message delivery does not go through the box: it uses the server's own registry of panes (a live one here, with a real socket) and the sign-in of the CLI and its token on the server (a fake `claude`, a fake lookup).
Pass: from barn no line reaches that pane, no `claude` is started and the token is sent nowhere; the three others deliver as before.
The sessions manager ([sessions_proxy], [sala_app], a listener here that counts what connects) and the server's own transcripts are not behind the box either. Pass: from barn none of the doors that pass a call on connects,
the owner calling included, and no transcript of the server is found; the three others reach both as before.

    tests/run-suite member_agents_box        -> exit 0 / 1"""
import io, json, os, pathlib, re, socket, statistics, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _fake_ssh, _env

CHILD = len(sys.argv) > 1 and sys.argv[1] == "--board"
HOST, MARK, AGENT = "agents.example.invalid", "OWNERSESSIONMARK", "falcon-build"
SID = "00000000-0000-4000-8000-000000000001"
BOARDS = {"main": "ada", "den": "ada", "barn": "pia", "solo": "ada"}      # board -> the person its items wait on
MEMBERS = {"ada": ["main", "den"], "pia": ["den", "barn"]}
ROUNDS = 5
LOCAL, REPO, DEPLOY = "acme/local", "acme/widgets", "deploy.example.invalid"      # a [released.repos] repository whose live checkout is on another machine
PANE, NOBODY = "heron-ops", "wren-docs"      # a pane in the server's own registry that no board's fleet view lists, and a name nothing lists at all
CSE = "cse_" + "0b" * 12
OWN_SID = "00000000-0000-4000-8000-000000000003"      # a session of the server's own, with a transcript there

fails = []


def check(name, cond, got=None):
    if not cond:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def make_config(root, name, manager):
    d = root / name; now = time.time()
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", d), ("store", d / "store"), ("markdown", d / "board.md"), ("brain", d / "brain"), ("state", d / "state"), ("secrets", d / "secrets"),
                     ("project_touch", d / "touch"), ("rules", d / "RULES.md")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    for pat, rep in ((r"(?m)^git = true", "git = false"), (r"(?m)^latest_lookups = true", "latest_lookups = false"), (r"(?m)^panel = true", "panel = false"),
                     (r'(?m)^slack_command = ""', 'slack_command = "post-slack"'), (r'(?m)^command = \["claude"\]', 'command = ["model-cli"]')):
        toml, n = re.subn(pat, rep, toml, count=1); assert n == 1, pat
    toml = _instance._set(toml, "router", "login_shell", "false")
    toml = _instance._set(toml, "autospawn", "enabled", "true")
    toml = _instance._set(toml, "autospawn", "sala", '"sala"')
    toml = _instance._set(toml, "client", "session_links", '"~/.local/state/salamander/fleet"')
    toml = _instance._set(toml, "client", "lanes_file", '"~/.local/state/salamander/lanes.tsv"')
    toml = _instance._set(toml, "client", "session_view", '"https://view.example.invalid/{id}"')
    if name in ("main", "solo"):      # the other boards of the instance take the main one's
        toml = _instance._set(_instance._set(toml, "agents_box", "ssh", f'"{HOST}"'), "agents_box", "control_persist", "0")
    if name in ("main", "solo"):
        toml += f'\n[released.repos]\n"{REPO}" = {{ checkout = "~/widgets", ssh = "{DEPLOY}" }}\n"{LOCAL}" = {{ checkout = "/srv/demo/work" }}\n'
    if name in ("main", "solo"):
        toml += f'\n[sessions_proxy]\nurl = "https://127.0.0.1:{manager}"\nhost = "sessions.example.invalid"\nkey_file = "{root / "relay.key"}"\n[sala_app]\n'
    if name != "solo":
        toml += f'\n[web]\npath_prefix = "{name}"\n' if name != "main" else ""
        toml += f'\n[behind_frontdoor]\nmembers_file = "{root / "members.json"}"\nboard_name = "{name}"\nidentity_secret_file = "{d / "secrets/identity"}"\n'
    for sub in ("store/a", "fleet/a", "state", "secrets", "brain/projects", "touch"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    (d / "secrets/identity").write_text("x" * 48); (d / "secrets/identity").chmod(0o600)
    (d / "stackshot.toml").write_text(toml, encoding="utf-8")
    (d / "RULES.md").write_text("# rules\n\n- a rule.\n", encoding="utf-8")
    (d / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (d / "fleet/a/sessions.json").write_text(json.dumps({SID: {"name": AGENT, "machine": "a", "seen": now}}))
    (d / "store/next-id").write_text("40"); (d / "store/anchors.json").write_text("{}")
    (d / "store/projects.json").write_text(json.dumps({"pages": {"projects/shed": {"title": "Shed", "name": "Shed", "org": "work", "tags": [], "type": "project", "session": AGENT,
                                                                                 "agents": {AGENT: "builds it"}, "back_agents": {AGENT: "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (d / "brain/projects/shed.md").write_text("---\ntitle: Shed\n---\n\n# Shed\n")
    who = BOARDS[name]
    for i, meta in ((1, {"mover": AGENT, "next": f"{AGENT}: build it"}),
                    (2, {"needs": ["decision"], "ask": "Decide: go ahead? · Recommend: yes · Stakes: low · By: Mon", "next": f"{who}: decide it"}),
                    (3, {"mover": AGENT, "next": f"{AGENT}: test it"})):
        (d / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {name} item {i}", "description": "- A fixture item.", "status": "open", "updated": now - 7200,
                                                         "state_updated": now - 7200, "confirmed": now - 7200, "created": now - 7200, "metadata": {"owner": SID, "project": "projects/shed", **meta}}))


def make_box(home):
    """What the agents' box holds, all of it the owner's: the fleet tool, the model CLI, the Slack script, the CLI's registry, the session store, the prompt stamps, a transcript and the lane files."""
    now = time.time()
    row = json.dumps({"sessions": [{"name": AGENT, "uuid": SID, "state": "running", "note": MARK}]})
    for name, body in (("sala", f"#!/bin/sh\ncase \"$1\" in sessions) echo '{row}';; chat) echo '{{\"m1\": {{\"state\": \"drawn\"}}}}';; *) echo '{{\"name\": \"eng-1\"}}';; esac\n"),
                       ("model-cli", "#!/bin/sh\ncat >/dev/null\necho '{\"result\": \"[]\", \"usage\": {}}'\n"),
                       ("post-slack", "#!/bin/sh\ncat >/dev/null\n")):
        p = home / ".local/bin" / name
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(body); p.chmod(0o755)
    files = {".claude/sessions/1.json": json.dumps({"pid": os.getpid(), "kind": "interactive", "name": AGENT, "sessionId": SID, "status": "idle", "statusUpdatedAt": now * 1000}),
             ".local/state/salamander/fleet/a/sessions.json": json.dumps({SID: {"name": AGENT, "url": f"https://link.example.invalid/{MARK}", "machine": "a", "seen": now}}),
             f".local/state/stackshot/prompts/{SID}": str(now),
             f".claude/projects/-srv-demo-work/{SID}.jsonl": json.dumps({"uuid": "m1", "type": "user", "message": {"role": "user", "content": MARK}}) + "\n",
             ".local/state/salamander/lane-names.json": json.dumps({"lanes": {}}), ".local/state/salamander/lanes.tsv": f"%1\tlane1\t{MARK}\n"}
    for rel, text in files.items():
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
    git = ["git", "-C", str(home / "widgets"), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for args in (["init", "-q", "-b", "main", str(home / "widgets")], [*git[1:], "commit", "-q", "--allow-empty", "-m", "base"], [*git[1:], "checkout", "-q", "-b", "topic"],
                 [*git[1:], "commit", "-q", "--allow-empty", "-m", "work"], [*git[1:], "checkout", "-q", "main"], [*git[1:], "merge", "-q", "--no-ff", "topic", "-m", "Merge pull request #7 from acme/topic"]):
        subprocess.run(["git", *args], check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})


def make_server(home, short):
    """What the server's own box holds of the owner's: a live pane in the CLI's registry (its socket is listened on here), the CLI and its sign-in token. → (lines the pane got, the CLI's call log)."""
    got, path, calls = [], str(short / "pane.sock"), short / "claude.log"
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(path); sock.listen(8)

    def serve():
        while True:
            conn, _ = sock.accept()
            with conn, conn.makefile("r", encoding="utf-8") as f:
                got.append(f.read())

    threading.Thread(target=serve, daemon=True).start()
    for rel, text in {".claude/sessions/2.json": json.dumps({"pid": os.getpid(), "name": PANE, "sessionId": "00000000-0000-4000-8000-000000000002", "messagingSocketPath": path}),
                      ".claude/.credentials.json": json.dumps({"claudeAiOauth": {"accessToken": "fixture-token"}}),
                      f".claude/projects/-srv-demo-server/{OWN_SID}.jsonl": json.dumps({"type": "user"}) + "\n",
                      ".local/bin/claude": f'#!/bin/sh\nprintf "%s" "$*" | tr "\\n" " " >> {calls}\necho >> {calls}\necho "Sent to cloud session"\n'}.items():
        p = home / rel
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
    (home / ".local/bin/claude").chmod(0o755)
    return got, calls


def message_probes():
    """Each way a line of this board could leave through the server's own registry or sign-in, asked as the server asks it (push.py as a program of its own)."""
    import urllib.request
    from stackshot import paths as _paths
    from stackshot.core import cloud
    from stackshot.fleet import push
    from stackshot.service import messaging

    def run(*args, src="msg"):
        p = subprocess.run([sys.executable, _paths.program("fleet", "push"), *args], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "ANCHOR_PUSH_SOURCE": src, "ANCHOR_PUSH_MODE": "local", "PUSH_INBOX_WAIT": "0"})
        return [p.returncode, p.stdout.strip()]

    def flush(name):
        push.Q = str(pathlib.Path(push.A) / "queue-msg")
        push.enqueue(name, "a queued line", "pia")
        return run("--flush", name)[0]

    out = {"pane": run("--from", "pia", PANE, "a line for the pane"), "hub pane": run("--from", "anchor-hub", PANE, "a notice", src="hub")[0],
           "nobody": run("--from", "pia", NOBODY, "a line for no one"), "cloud": run("--from", "pia", CSE, "a line for a cloud session"),
           "flush pane": flush(PANE), "flush cloud": flush(CSE), "list": PANE in run("--list")[1], "reply to cloud": messaging._reachable(CSE, {})}
    asked = []

    def fake(req, timeout=0):
        asked.append(req.full_url)
        return io.BytesIO(json.dumps({"response_shape": {"title": "owner title"}}).encode())

    keep, urllib.request.urlopen = urllib.request.urlopen, fake
    try:
        out["cloud title"] = [cloud.info(CSE)["title"], len(asked)]
    finally:
        urllib.request.urlopen = keep
    return out


def make_manager(log):
    """The sessions manager's listener: a port that writes a line for each connection and hangs up. → its port."""
    sock = socket.socket(socket.AF_INET)
    sock.bind(("127.0.0.1", 0)); sock.listen(16)

    def serve():
        while True:
            conn, _ = sock.accept()
            with open(log, "a") as f:
                f.write("connect\n")
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    return sock.getsockname()[1]


def manager_probes(app, prefix, log):
    """Every door that passes a call on to the sessions manager → the connections it made. The sign-in of the board is off here, so the owner calling is played: that is the most any board could be asked.
    The app's routes and the socket are at the root address only, the sessions page under the board's own prefix as well."""
    import asyncio
    from starlette.testclient import TestClient
    from stackshot.web import sala_owner
    from stackshot.web.auth import signin
    from stackshot.web.routes import sessions_proxy as sp
    count = lambda: len(pathlib.Path(log).read_text().splitlines()) if os.path.exists(log) else 0
    keep = sp.is_owner, signin._ui_email, signin._ui_signed_address, signin._ui_guard
    sp.is_owner = lambda address: True
    signin._ui_email = signin._ui_signed_address = lambda *a, **k: "ada@example.invalid"
    signin._ui_guard = lambda *a, **k: None
    out = {}
    try:
        with TestClient(app, raise_server_exceptions=False) as web:
            def socket_door():
                try:
                    with web.websocket_connect("/sessions/tty/ws", headers=here) as ws:
                        ws.receive_text()
                except Exception:  # noqa: BLE001  (refused or hung up on: what counts is the connection)
                    pass

            here = {"origin": "http://testserver"}      # a write of the board's own page
            doors = {f"{m} {p}": (lambda m=m, p=p: web.request(m, (prefix if p.startswith("/sessions") else "") + p, headers=here, follow_redirects=False)) for m, p in (
                ("POST", "/app-signin/nonce"), ("POST", "/app-signin/google"), ("POST", "/app-signin/pickup"), ("GET", "/app-signin/signout"), ("GET", "/app-update/latest"),
                ("GET", "/app-update/apk"), ("GET", "/app-signin/start"), ("POST", "/api/call-record"), ("GET", "/sessions/"), ("POST", "/sessions/api/upload"))}
            doors["socket"] = socket_door
            doors["cookie check"] = lambda: asyncio.run(sala_owner.verify("fixture-cookie"))
            for label, door in doors.items():
                before = count()
                answer = door()
                time.sleep(0.05)      # the listener's thread has written its line
                out[label] = [count() - before, getattr(answer, "status_code", None)]
    finally:
        sp.is_owner, signin._ui_email, signin._ui_signed_address, signin._ui_guard = keep
    return out


# ------------------------------------------------------------------------------------------------ one board, in a process of its own
def settle():
    """The copies made on threads of their own have ended."""
    for t in threading.enumerate():
        if t.name == "agentbox-refresh":
            t.join(30)


def board(name, d, log):
    os.environ.update(STACKSHOT_CONFIG=f"{d}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{d}/fleet")
    os.environ.pop("STACKSHOT_URL", None); os.environ.pop("STACKSHOT_SALA", None); os.environ.pop("STACKSHOT_READ_ONLY", None)
    from starlette.testclient import TestClient
    from stackshot.web import server, publish as _publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.core import agentbox as ab, config as _cfg, lanes
    from stackshot.anchors import anchors as anc
    from stackshot.fleet import clients, liveness, sessions_registry
    from stackshot.model import said
    from stackshot.router import router
    from stackshot.service import autospawn, checks, foryou_slack, member_sources, messaging, released, released_live, runner, store, telling, writes
    _env.no_publish()
    telling.tell_woken = telling.tell_own_move = lambda *a, **k: None
    telling.tell_kind = lambda *a, **k: None
    logged = lambda: len(pathlib.Path(log).read_text().splitlines()) if os.path.exists(log) else 0

    def fresh():
        settle(); ab._SPECS.clear(); ab._GLOB.clear(); ab._DOWN[0] = 0.0

    with writes.ITEM_LOCK:
        for i in (1, 2, 3):
            writes.save(f"a{i}", store._load(f"a{i}"))
    out = {"withheld": bool(getattr(ab, "withheld", lambda: False)())}

    clients._links_dir(); settle()      # as the server's start does
    r = runner.make()
    took = []
    for _ in range(ROUNDS):
        r._pace_end = r._ten_at = None      # every round a full one
        t0 = time.monotonic(); r.run_round(event=True); took.append(time.monotonic() - t0)
        settle()
    out["round_ms"] = round(statistics.median(took) * 1000, 1)
    out["tick_errors"] = {t["name"]: t["last_error"] for t in r.status()["ticks"] if t["errors"]}

    app = server.mcp.http_app()
    paths = sorted({p for route in app.routes for p in [getattr(route, "path", "")] if p and "{" not in p and "GET" in (getattr(route, "methods", None) or ()) and not re.search(r"mcp|stream|events|wait", p)})
    prefix = "" if name in ("main", "solo") else f"/{name}"
    codes = {}
    fresh(); sessions_registry._CACHE["at"] = -1e9; before = logged()      # the pages' registry read is due again
    with TestClient(app, raise_server_exceptions=False) as web:
        for p in paths + [f"{prefix}/items/a{i}" for i in (1, 2, 3)] + [f"{prefix}/projects/shed"]:
            codes[p] = web.get(p).status_code
    settle()
    out.update(pages=len(codes), server_errors=[p for p, c in codes.items() if c >= 500 and c not in (502, 503)], page_calls=logged() - before)

    remote = ab.RemoteFile(str(pathlib.Path(log).parent / f"home/.claude/projects/-srv-demo-work/{SID}.jsonl"))
    sessions = pathlib.Path("~/.claude/sessions").expanduser()
    probes = {
        "session list": lambda: [x.get("note") for x in anc.sala_rows() or []],
        "delivered": lambda: anc.sala_delivered(AGENT, ["m1"])[0],
        "spawn request": lambda: autospawn.ask_sala("a12", "projects/shed", AGENT, name)[0],
        "model call": lambda: router.run_call("rule this")["status"],
        "slack post": lambda: foryou_slack._for_you_slack_post("urgent"),
        "pane registry": lambda: liveness.pane_row([AGENT], [SID], sessions) is not None,
        "pane registered": lambda: liveness.registered([AGENT], [SID], sessions),
        "session links": lambda: (clients.session_links(), settle(), clients.session_links())[2].get(SID, ""),
        "registry check": lambda: clients.require_links_copy(answering=True),
        "prompt stamps": lambda: sorted(f.name for f in ab.prompts_dir().iterdir() if f.is_file()),
        "transcript lookup": lambda: str(said.locate(SID, ["~/.claude/projects"]) or ""),
        "transcript id": lambda: messaging._transcript_here(SID),
        "transcript read": lambda: len(ab.grep_lines(remote, all_of=[MARK])),
        "lane record": lambda: checks.lanes_file().exists(),
        "lane names": lambda: (lanes.path().exists(), settle(), lanes.path().exists())[2],
        "command": lambda: ab.run(["sala", "sessions", "--json"]).returncode,
    }
    def report():
        """What a release report reads of the checkout: one session, then the answers it left."""
        with released_live.reading():
            co = released_live.released_foreign(REPO)
            try:
                released_live.foreign_ahead(co, "", 50)
                return bool(released_live.git_commit("HEAD", co))
            except released_live.Unread:
                return "unread"

    def named():
        member_sources.restricted = lambda who: True      # any member who is no admin of the instance
        return not member_sources.refusal("create", {"subject": f"{REPO}#7"}, "pia@example.invalid")

    def listed():
        """Which entries the refusal of another repository's pull request names."""
        try:
            released.released("https://github.com/acme/other/pull/1")
        except Exception as e:  # noqa: BLE001
            return [r for r in (LOCAL, REPO) if r in str(e)]

    probes.update({
        "released merges": lambda: sorted(released_live.foreign_prs(REPO)[1]),
        "released live": lambda: released_live.foreign_live(REPO, released_live.foreign_prs(REPO)[0]),
        "release report": report,
        "released name": named,
        "released refusal": listed,
    })
    out["probes"] = {}
    for label, probe in probes.items():
        fresh()
        before = logged()
        try:
            got = probe()
        except Exception as e:  # noqa: BLE001
            got = f"raised {type(e).__name__}"
        settle()
        out["probes"][label] = {"got": got, "calls": logged() - before}

    out["message"] = message_probes()
    out["server transcript"] = said.find_transcript(OWN_SID, ["~/.claude/projects"]) is not None
    out["manager"] = manager_probes(server.mcp.http_app(), prefix, pathlib.Path(d).parent / "manager.log")

    if name == "barn":
        from stackshot.core import members
        keep = _cfg.CFG["agents_box"]
        _cfg.CFG["agents_box"] = {}
        out["no_box"] = [bool(getattr(ab, "withheld", lambda: False)()), ab.argv(["sala"])]
        _cfg.CFG["agents_box"] = keep
        file = pathlib.Path(d).parent / "members.json"
        text = file.read_text()
        both = json.loads(text); both["ada"]["boards"].append("barn")
        file.write_text(json.dumps(both)); out["joined"] = bool(getattr(ab, "withheld", lambda: False)())
        file.write_text("not json"); out["unreadable"] = bool(getattr(ab, "withheld", lambda: False)())
        file.write_text(text)
    print("RESULT " + json.dumps(out, default=str), flush=True)


if CHILD:
    board(sys.argv[2], sys.argv[3], sys.argv[4])
    sys.exit(0)


# ------------------------------------------------------------------------------------------------ the run
root = pathlib.Path(_scratch.mkdtemp(prefix="member-box-"))
(root / "members.json").write_text(json.dumps({k: {"boards": v, "emails": [f"{k}@example.invalid"]} for k, v in MEMBERS.items()}))
(root / "relay.key").write_text(os.urandom(32).hex()); (root / "relay.key").chmod(0o600)
manager = make_manager(root / "manager.log")
for n in BOARDS:
    make_config(root, n, manager)
assert os.environ["HOME"] == os.environ["STACKSHOT_TEST_HOME"], "the instance config is only ever written under the suite's own HOME"
link = pathlib.Path(os.path.expanduser("~/.config/stackshot/stackshot.toml"))
link.parent.mkdir(parents=True, exist_ok=True)
ssh = _fake_ssh.FakeSsh(root / "box")
make_box(ssh.home)
received, cli_log = make_server(pathlib.Path.home(), pathlib.Path(_scratch.mkdtemp(prefix="mbs-", short=True)))
results, calls, lines, started = {}, {}, {}, {}
try:
    link.symlink_to(root / "main/stackshot.toml")
    with ssh:
        for n in BOARDS:
            ssh.clear()
            received.clear(); cli_log.unlink(missing_ok=True)
            p = subprocess.run([sys.executable, os.path.abspath(__file__), "--board", n, str(root / n), str(ssh.log)], capture_output=True, text=True, timeout=600)
            line = next((ln for ln in reversed(p.stdout.splitlines()) if ln.startswith("RESULT ")), "")
            if not line:
                raise SystemExit(f"board {n} did not finish (exit {p.returncode}): {(p.stdout + p.stderr)[-3000:]}")
            results[n], calls[n] = json.loads(line[7:]), ssh.calls()
            time.sleep(0.5)      # the listener's thread has read what the last send wrote
            lines[n], started[n] = list(received), cli_log.read_text().splitlines() if cli_log.exists() else []
finally:
    link.unlink(missing_ok=True)

for n, r in results.items():
    print(f"{n}: minute round median {r['round_ms']} ms, {r['pages']} pages, {len(calls[n])} ssh calls", flush=True)

barn = results["barn"]
check("a member board makes no ssh call", not calls["barn"], (len(calls["barn"]), [c[-1][:120] for c in calls["barn"][:6]]))
check("a member board's pages ask nothing of the box", barn["page_calls"] == 0, barn["page_calls"])
check("a member board is withheld", barn["withheld"])
for label, p in barn["probes"].items():
    check(f"member board, {label}: no call", p["calls"] == 0, p)
EMPTY = {"session list": [], "delivered": None, "spawn request": "raised BoxError", "model call": "spawn", "pane registry": False, "pane registered": False, "session links": "",
         "registry check": None, "prompt stamps": [], "transcript lookup": "", "transcript id": False, "transcript read": "raised BoxError", "lane record": False, "lane names": False, "command": "raised BoxError",
         "released merges": [], "released live": f"the checkout of {REPO} cannot be read", "release report": "unread", "released name": False, "released refusal": [LOCAL]}
for label, want in EMPTY.items():
    check(f"member board, {label}: nothing", barn["probes"][label]["got"] == want, barn["probes"][label])
check("member board, slack post: no Slack path", str(barn["probes"]["slack post"]["got"]).startswith("no Slack path"), barn["probes"]["slack post"])

for n in ("main", "den", "solo"):
    r = results[n]
    check(f"{n}: reaches the box", calls[n] and not r["withheld"], (len(calls[n]), r["withheld"]))
    got = {k: v["got"] for k, v in r["probes"].items()}
    want = {"session list": [MARK], "delivered": {"m1": {"state": "drawn"}}, "spawn request": 0, "model call": "ok", "slack post": "", "pane registry": True, "pane registered": True,
            "session links": f"https://link.example.invalid/{MARK}", "registry check": None, "prompt stamps": [SID], "transcript id": True, "transcript read": 1, "lane record": True, "lane names": True, "command": 0,
            "released merges": [7], "released live": "", "release report": True, "released name": True, "released refusal": [LOCAL, REPO]}
    for label, value in want.items():
        check(f"{n}, {label}: the box's answer", got[label] == value, got[label])
    check(f"{n}, transcript lookup: the box's file", str(got["transcript lookup"]).endswith(f"{SID}.jsonl"), got["transcript lookup"])
    for label, p in r["probes"].items():
        if label not in ("released name", "released refusal"):      # they read the table only
            check(f"{n}, {label}: asks the box", p["calls"] > 0, p)
    check(f"{n}: its pages ask the box", r["page_calls"] > 0, r["page_calls"])
for n, r in results.items():
    check(f"{n}: no page errors", not r["server_errors"], r["server_errors"])
    check(f"{n}: no tick errors", not r["tick_errors"], r["tick_errors"])
check("a member board with no agents' box set is as before", barn["no_box"] == [False, ["sala"]], barn["no_box"])
check("the owner joining the board opens the box to it", barn["joined"] is False, barn["joined"])
check("an unreadable members file keeps it closed", barn["unreadable"] is True, barn["unreadable"])

m = barn["message"]
check("a member board's lines reach no pane of the server", not lines["barn"], lines["barn"])
check("a member board starts no claude of the server", not started["barn"], started["barn"])
check("member board, pane line: not delivered", m["pane"][0] == 4 and m["pane"][1].startswith("not delivered"), m["pane"])
check("member board, unlisted name: not queued for the server's panes", m["nobody"][0] == 4 and m["nobody"][1].startswith("not delivered"), m["nobody"])
check("member board, cloud line: not delivered", m["cloud"][0] == 4 and m["cloud"][1].startswith("not delivered"), m["cloud"])
check("member board, queued lines: not flushed", (m["flush pane"], m["flush cloud"]) == (3, 4), m)
check("member board: no pane listed, no reply to a cloud sender", not m["list"] and not m["reply to cloud"], m)
check("member board: no lookup with the server's token", m["cloud title"] == ["", 0], m["cloud title"])
for n in ("main", "den", "solo"):
    m = results[n]["message"]
    check(f"{n}: the server's pane gets its lines", len(lines[n]) == 3 and m["pane"][0] == 0 and m["hub pane"] == 0 and m["flush pane"] == 0, (lines[n], m))
    check(f"{n}: cloud lines go out", len(started[n]) == 2 and m["cloud"][0] == 0 and m["flush cloud"] == 0, (started[n], m))
    check(f"{n}: the rest is as before", m["nobody"][1].startswith("queued") and m["list"] and m["reply to cloud"] and m["cloud title"] == ["owner title", 1], m)

for label, (sent, status) in barn["manager"].items():
    check(f"member board, manager, {label}: nothing sent", sent == 0, (sent, status))
check("member board: no transcript of the server", not barn["server transcript"])
for n in ("main", "den", "solo"):
    for label, (sent, status) in results[n]["manager"].items():
        check(f"{n}, manager, {label}: reaches it", sent > 0, (sent, status))
    check(f"{n}: the server's transcript is found", results[n]["server transcript"])

print(f"{len(fails)} failures" if fails else "PASS", flush=True)
sys.exit(1 if fails else 0)
