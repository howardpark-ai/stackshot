"""Scenario: vm/start.py, the step inside a user VM that installs the agent software and starts the member's two agents, run as the command it is against a made-up home
and stand-ins for every program it starts (`claude`, `sala`, `stackshot`, salamander's install, `git`, `tmux`, `systemctl`). No VM is booted and nothing is downloaded.
Also the first boot's setup script that vm/create.py gives a guest, as far as it can be read without a guest.

    tests/run-suite vm_start        -> exit 0 / 1"""
import atexit, json, os, pathlib, shutil, signal, stat, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, os.path.join(STACK, "vm"))
import _scratch
import create

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


ROOT = pathlib.Path(_scratch.mkdtemp(prefix="vmstart-"))
HOME, BIN, GUEST, CALLS = ROOT / "home", ROOT / "bin", ROOT / "guest", ROOT / "calls"
TOKEN, RELAY = "t" * 43, "r" * 43
KEYS = {"pat-cos": "ssk_" + "F" * 43, "pat-cos-back": "ssk_" + "B" * 43}
URL = "https://board.example.test/pat"


def script(path, body):
    """a stand-in: it records its name and arguments, then does `body`"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\nimport json, os, pathlib, shutil, sys\nROOT = pathlib.Path({str(ROOT)!r})\nargs = sys.argv[1:]\n"
                    f"open(ROOT / 'calls', 'a').write(json.dumps([{path.name!r}, *args]) + '\\n')\n{body}\n")
    path.chmod(0o755)


# a tmux pane as start.py reads one: a process, and under it one whose name the kernel gives as `claude`. Each is this test's own child, in a group of its own
PANE = ("import os, time\nif os.fork() == 0:\n    open('/proc/self/comm', 'w').write('claude')\n    print(os.getpid(), flush=True)\n    time.sleep(900)\nelse:\n    os.wait()\n")
panes = {}
for name in KEYS:
    p = subprocess.Popen([sys.executable, "-c", PANE], stdout=subprocess.PIPE, text=True, start_new_session=True)
    atexit.register(lambda p=p: (os.killpg(p.pid, signal.SIGKILL), p.wait()))
    panes[name] = (p.pid, int(p.stdout.readline()))


def machine():
    """a fresh guest: what cloud-init left, and what vm/agents.py put in the home"""
    for d in (HOME, BIN, GUEST, ROOT / "repo", ROOT / "tmux", ROOT / "managed"):
        shutil.rmtree(d, ignore_errors=True)
    CALLS.write_text("")
    (ROOT / "tmux").mkdir()
    for name in ("uv", "ttyd", "caddy"):
        script(BIN / name, "")
    script(BIN / "systemctl", "if 'show-environment' in args:\n    print(os.environ.get('UNIT_ENV', ''))\n    sys.exit(int(os.environ.get('UNIT_RC', '0')))")
    script(BIN / "claude", "print(os.environ.get('SAYS', ''))")
    script(BIN / "tmux", "if args[0] == 'show-environment':\n    print(os.environ.get('TMUX_ENV', ''))\nelif args[0] == 'list-panes':\n    f = ROOT / 'tmux' / args[args.index('-t') + 1].strip('=:')\n    print(f.read_text() if f.exists() else '')\nelse:\n    sys.exit(0 if (ROOT / 'tmux' / args[-1].lstrip('=')).exists() else 1)")
    script(BIN / "git", "if args[0] == 'clone':\n    shutil.copytree(ROOT / 'repo', args[-1])")
    (BIN / "python3").symlink_to(sys.executable)
    # what `git clone` gives: salamander's install puts `sala` in ~/.local/bin, and `sala spawn` makes a tmux session of the name. Both print a secret, as a careless one would
    script(ROOT / "repo/contrib/member/install.sh",
           f"sala = pathlib.Path(os.environ['HOME']) / '.local/bin/sala'\nsala.parent.mkdir(parents=True, exist_ok=True)\nshutil.copy(ROOT / 'sala', sala)\nprint('key is {RELAY}')\n"
           "sys.exit(int(os.environ.get('INSTALL_RC', '0')))")
    # as `sala spawn` does: the session first, then claude in it, then its name; SALA_FAILS names one that stops before the name (a first-run question, say)
    script(ROOT / "sala", "if args[0] == 'lane':\n    sys.exit(int(os.environ.get('LANE_RC', '0')))\n"
           f"pane, claude = {panes!r}[args[1]]\n(ROOT / 'tmux' / args[1]).write_text(str(pane))\n"
           "reg = pathlib.Path(os.environ['HOME']) / '.claude/sessions'\nreg.mkdir(parents=True, exist_ok=True)\nfailed = os.environ.get('SALA_FAILS') == args[1]\n"
           "(reg / f'{claude}.json').write_text(json.dumps({'name': 'unnamed' if failed else args[1]}))\nsys.exit(1 if failed else 0)")
    (ROOT / "repo/contrib/member/settings.py").write_text(f"import json, sys\nopen({str(CALLS)!r}, 'a').write(json.dumps(['settings.py', *sys.argv[1:]]) + '\\n')\n")
    script(HOME / "stackshot/bin/stackshot", f"print('token -> (not shown)')\nprint('and {TOKEN}')")
    (GUEST / "signins").mkdir(parents=True)
    for path, line in ((GUEST / "signins/client.url", URL + "/"), (GUEST / "signins/client.token", TOKEN), (GUEST / "relay.key", RELAY), (GUEST / "tls.crt", "cert"), (GUEST / "tls.key", "key")):
        path.write_text(line + "\n"); path.chmod(0o600)
    store = HOME / ".local/state/salamander/agent-keys"; store.mkdir(parents=True)
    for name, key in KEYS.items():
        (store / f"{name}.key").write_text(key + "\n"); (store / f"{name}.key").chmod(0o600)


def run(*args, says=None, extra=None):
    CALLS.write_text("")
    env = {"HOME": str(HOME), "PATH": str(BIN), "SAYS": json.dumps(says or {"loggedIn": True, "authMethod": "claude.ai"}), **(extra or {})}
    argv = args or ("--board", "pat", "--email", "pat@example.test", "--origin", "https://pat.example.test")
    r = subprocess.run([sys.executable, os.path.join(STACK, "vm/start.py"), *argv, "--signins", str(GUEST / "signins"), "--guest-dir", str(GUEST), "--managed-settings", str(ROOT / "managed")],
                       capture_output=True, text=True, env=env, timeout=120)
    return r.returncode, r.stdout + r.stderr, [json.loads(line) for line in CALLS.read_text().splitlines()]


def steps(calls):
    """the calls that change something, each as a few words"""
    said = []
    for c in calls:
        if c[0] in ("claude", "uv", "ttyd", "caddy") or c[0] == "tmux":
            continue
        said.append({"stackshot": "client-install", "install.sh": "member-install", "git": "git", "systemctl": "systemctl", "settings.py": "trust", "sala": "sala"}[c[0]]
                    + (f" {c[1]} {c[2]}" if c[0] == "sala" else f" {pathlib.Path(c[3]).name}" if c[0] == "settings.py" else ""))
    return [s for s in said if s != "systemctl"]


machine()
rc, out, calls = run()
check("first run ends well", rc == 0, (rc, out))
check("the order: client install, salamander's clone, its install, then front and back, each trusted before it is spawned",
      steps(calls) == ["client-install", "git", "git", "member-install", "trust front", "sala spawn pat-cos", "trust back", "sala spawn pat-cos-back"], steps(calls))
by = {c[0]: c[1:] for c in calls}
check("client install takes the token by its file and prints no diff", by["stackshot"] == ["client", "install", "--url", URL, "--token-file", str(GUEST / "signins/client.token"), "--no-diff"], by["stackshot"])
given = dict(zip(by["install.sh"][::2], by["install.sh"][1::2], strict=True))
check("the member install gets the given address, the browser's address, the board's and the VM's three files",
      given == {"--board": "pat", "--email": "pat@example.test", "--origin": "https://pat.example.test", "--mcp-url": URL + "/mcp", "--proxy-key-file": str(GUEST / "relay.key"),
                "--tls-cert": str(GUEST / "tls.crt"), "--tls-key": str(GUEST / "tls.key")}, given)
check("salamander is put at the pinned commit", any(c[0] == "git" and c[-1] == "9dfad6fce6d38a8a7441585cce6a342439e33366" and "reset" in c for c in calls), calls)
check("the tmux server and the restore at start are turned on", ["systemctl", "--user", "enable", "--now", "tmux.service"] in calls and ["systemctl", "--user", "enable", "sala-restore.service"] in calls, calls)
log = HOME / ".local/state/stackshot-vm/start.log"
text = log.read_text()
secrets = [TOKEN, RELAY, *KEYS.values()]
check("there is a log, the account's alone", "done: pat-cos and pat-cos-back" in text and stat.S_IMODE(log.stat().st_mode) == 0o600, text)
check("no secret is on a command line, printed or logged", not any(s in out or s in text or s in json.dumps(calls) for s in secrets), (out, calls))

rc, out, calls = run()
check("run again: no second agent, no second clone", rc == 0 and steps(calls) == ["client-install", "member-install"] and out.count("up already") == 2, (rc, out, steps(calls)))
(ROOT / "tmux/pat-cos-back").unlink()
rc, out, calls = run()
check("run again with one agent gone: that one alone is started", rc == 0 and [s for s in steps(calls) if s.startswith("sala")] == ["sala spawn pat-cos-back"], (rc, out, steps(calls)))

# a session with claude gone from it, only its shell left
(HOME / f".claude/sessions/{panes['pat-cos'][1]}.json").unlink()
rc, out, calls = run()
check("an agent whose claude is gone is named and the exit is not 0", rc == 1 and "pat-cos: NOT up" in out and "done:" not in out and not any(c[0] == "sala" for c in calls), (rc, out))

machine()
rc, out, calls = run(extra={"SALA_FAILS": "pat-cos"})
check("a failed spawn that leaves its session is a failure", rc == 1 and (ROOT / "tmux/pat-cos").exists(), (rc, out))
rc, out, calls = run()
check("run again after it: that agent is named as not up, the other is started, nothing is killed or spawned twice, and the exit is not 0",
      rc == 1 and "pat-cos: NOT up" in out and "pat-cos-back: started" in out and "done:" not in out and [s for s in steps(calls) if s.startswith("sala")] == ["sala spawn pat-cos-back"]
      and not any(c[:2] == ["tmux", "kill-session"] for c in calls), (rc, out, steps(calls)))

machine()
rc, out, calls = run(extra={"INSTALL_RC": "2"})
check("a failed install starts no agent and is logged", rc == 1 and not any(c[0] == "sala" for c in calls) and "stopped:" in (HOME / ".local/state/stackshot-vm/start.log").read_text(), (rc, out))


# this checkout's own `client install` and install.sh, in a guest whose user manager cannot start the puller
machine()
(HOME / ".claude").mkdir()
(HOME / ".claude/settings.json").write_text(json.dumps({"env": {"OTHER_TOOL_KEY": "from-the-settings-diff"}}))
script(BIN / "systemctl", "if 'restart' in args:\n    print('Job for the puller failed', file=sys.stderr)\n    sys.exit(1)")
script(BIN / "loginctl", "print('yes')")
script(BIN / "uv", "os.execv(sys.executable, [sys.executable, *args[args.index('python') + 1:]])")      # install.sh reads the config through `uv run`
script(HOME / "stackshot/bin/stackshot", f"os.environ['PATH'] += ':/usr/bin:/bin'\nos.execv(sys.executable, [sys.executable, {os.path.join(STACK, 'bin/stackshot')!r}, *args])")
rc, out, calls = run()
text = log.read_text()
check("a failed puller install is a failure that starts no agent", rc == 1 and "done:" not in out and "stopped:" in text and not any(c[0] == "sala" for c in calls), (rc, out))
check("its error lines are kept", all(line in text for line in ("Job for the puller failed", "FAILED to start stackshot-puller.service", "not started: stackshot-puller.service")), text)
check("the account's settings are not printed or logged", "from-the-settings-diff" not in out + text, out)
check("the hooks are added all the same", "client/hooks/" in (HOME / ".claude/settings.json").read_text())


def refused(name, want, *args, code=1, spoil=None, **how):
    machine()
    if spoil:
        spoil()
    rc, out, calls = run(*args, **how)
    check(f"refused, with nothing changed: {name}", rc == code and want in out and not steps(calls) and not (HOME / ".local/state/stackshot-vm").exists() and not any(s in out for s in secrets),
          (rc, out, calls))


GIVEN = {"--board": "pat", "--email": "pat@example.test", "--origin": "https://pat.example.test"}
for flag in GIVEN:
    refused(f"no {flag}", flag, *(x for pair in GIVEN.items() if pair[0] != flag for x in pair), code=2)
refused("an address that is none", "e-mail address", *(x for pair in {**GIVEN, "--email": "pat"}.items() for x in pair), code=2)
refused("an origin without https", "https://HOST", *(x for pair in {**GIVEN, "--origin": "pat.example.test"}.items() for x in pair), code=2)
refused("not signed in to Claude", "claude auth login", says={"loggedIn": False, "authMethod": "none"})
refused("vm/agents.py was not run", "vm/agents.py --board pat", spoil=lambda: (HOME / ".local/state/salamander/agent-keys/pat-cos.key").unlink())
refused("a program is missing", "not installed: caddy", spoil=lambda: (BIN / "caddy").unlink())
refused("no stackshot checkout", "git clone https://github.com/howardpark-ai/stackshot", spoil=lambda: shutil.rmtree(HOME / "stackshot"))
refused("no token in the VM", "client.token", spoil=lambda: (GUEST / "signins/client.token").unlink())
refused("no relay key", "relay.key", spoil=lambda: (GUEST / "relay.key").unlink())

# paid through Amazon Bedrock: a made-up credentials file in the made-up home, and no claude.ai sign-in
AWS_SECRET = "made-up-aws-secret"
BASE = ("--board", "pat", "--email", "pat@example.test", "--origin", "https://pat.example.test")
PAID = {"--bedrock-profile": "member", "--bedrock-region": "us-east-1", "--daily-model-usd": "12.50", "--model-day-start": "00:00+09:00"}
FULL = (*BASE, *(x for pair in PAID.items() for x in pair))
NOBODY = {"loggedIn": False, "authMethod": "none"}
CONFIG = HOME / ".config/salamander/config"


def creds():
    path = HOME / ".aws/credentials"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"[member]\naws_access_key_id = made-up-id\naws_secret_access_key = {AWS_SECRET}\n"); path.chmod(0o600)


machine()
creds()
CONFIG.parent.mkdir(parents=True); CONFIG.write_text("SALA_KEPT=1")
rc, out, calls = run(*FULL, says=NOBODY)
check("with Bedrock a run ends well with no claude.ai sign-in", rc == 0 and not any(c[0] == "claude" for c in calls), (rc, out))
check("the default lane is set after the install and before any agent is started",
      steps(calls) == ["client-install", "git", "git", "member-install", "sala lane default", "trust front", "sala spawn pat-cos", "trust back", "sala spawn pat-cos-back"], steps(calls))
given = next((c[1:] for c in calls if c[0] == "install.sh"), [])
check("the member install gets the daily stop as given", given[-4:] == ["--daily-model-usd", "12.50", "--model-day-start", "00:00+09:00"], given)
check("it asks salamander for the bedrock lane", ["sala", "lane", "default", "bedrock"] in calls, calls)
block = "SALA_LANE_BEDROCK_PROFILE=member\nSALA_LANE_BEDROCK_REGION=us-east-1\nSALA_LANE_FALLBACK_AUTO=off\n"
config = CONFIG.read_text()
check("the config gets the profile, the region and no automatic fallback, beside what was there", config.startswith("SALA_KEPT=1\n") and block in config, config)
text = (HOME / ".local/state/stackshot-vm/start.log").read_text()
held = [str(p.relative_to(HOME)) for p in HOME.rglob("*") if p.is_file() and AWS_SECRET in p.read_text(errors="replace")]
check("the AWS key is not printed, logged, passed on a command line or copied", AWS_SECRET not in out + text + json.dumps(calls) and held == [".aws/credentials"], (held, out))
rc, out, calls = run(*FULL, says=NOBODY)
check("run again, the config holds one block", rc == 0 and CONFIG.read_text() == config, (rc, out, CONFIG.read_text()))

# the page's way back: its command takes this step's lines out of the config and nothing else
page = pathlib.Path(STACK, "docs/user-vm.md").read_text()
undo = [line for line in page.splitlines() if line.startswith("sed -i ") and "start.py bedrock" in line]
if undo:
    subprocess.run(["/bin/bash", "-c", undo[0]], env={"HOME": str(HOME), "PATH": "/usr/bin:/bin"}, check=True, timeout=30)
check("the page's command to leave Bedrock takes this step's lines out of the config and keeps the rest", len(undo) == 1 and CONFIG.read_text() == "SALA_KEPT=1\n", (undo, CONFIG.read_text()))

machine()
creds()
rc, out, calls = run(*FULL, says=NOBODY, extra={"LANE_RC": "1"})
check("a lane salamander refuses starts no agent", rc == 1 and not any(c[:2] == ["sala", "spawn"] for c in calls), (rc, out))

machine()
creds()
rc, out, calls = run()
check("without the option the config and the lane are left alone", rc == 0 and not CONFIG.exists() and not any(c[:2] == ["sala", "lane"] for c in calls)
      and "--daily-model-usd" not in next(c for c in calls if c[0] == "install.sh"), (rc, out, calls))

refused("Bedrock set without the option", "CLAUDE_CODE_USE_BEDROCK is set here", spoil=creds, extra={"CLAUDE_CODE_USE_BEDROCK": "1"})
refused("with Bedrock, no credentials file", "holds no [member] profile", *FULL, says=NOBODY)
for var in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_USE_VERTEX", "AWS_BEARER_TOKEN_BEDROCK"):
    refused(f"with Bedrock, {var} is set", var, *FULL, says=NOBODY, spoil=creds, extra={var: "made-up"})
for var in ("CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SAFE_MODE", "CLAUDE_CODE_RESTRICTED"):
    refused(f"with Bedrock, {var} is set", f"{var} is set here", *FULL, says=NOBODY, spoil=creds, extra={var: "1"})
    refused(f"with Bedrock, the service manager holds {var}", f"the user's service manager holds {var}", *FULL, says=NOBODY, spoil=creds, extra={"UNIT_ENV": f"LANG=C\n{var}=1"})
    refused(f"with Bedrock, the running tmux server holds {var}", f"the running tmux server holds {var}", *FULL, says=NOBODY, spoil=creds, extra={"TMUX_ENV": f"-GONE\n{var}=1"})
refused("with Bedrock, a service manager that does not say its environment", "cannot tell", *FULL, says=NOBODY, spoil=creds, extra={"UNIT_RC": "1"})
machine()
rc, out, calls = run(extra={"UNIT_ENV": "CLAUDE_CODE_SIMPLE=1", "TMUX_ENV": "CLAUDE_CODE_SAFE_MODE=1"})
check("without Bedrock what the servers hold is not asked", rc == 0 and not any("show-environment" in c for c in calls), (rc, out))
for flag in PAID:
    refused(f"with Bedrock, no {flag}", "go together", *BASE, *(x for pair in PAID.items() if pair[0] != flag for x in pair), code=2, spoil=creds)
for flag, value in (("--daily-model-usd", "0"), ("--daily-model-usd", "off"), ("--model-day-start", "00:00"), ("--bedrock-region", "x y")):
    refused(f"with Bedrock, {flag} {value}", flag, *BASE, *(x for pair in {**PAID, flag: value}.items() for x in pair), code=2, spoil=creds)


# the first boot's script, and what cloud-init is told
spec = create.Spec("u1", 1, "192.0.2.10", 443, "", "ssh-ed25519 A", 2, 4096, 20, 20, 24001, [], "member")
data = json.loads(create.user_data(spec, "c", "k", "r").removeprefix("#cloud-config\n"))
check("the guest is given Ubuntu's packages", {"tmux", "python3", "git", "caddy", "ttyd"} <= set(data["packages"]) and data["package_update"] is True, data.get("packages"))
check("the first boot runs the setup for the account", data["runcmd"] == [[create.GUEST_SETUP_PATH, "member"]] and any(f["path"] == create.GUEST_SETUP_PATH and f["permissions"] == "0755" for f in data["write_files"]))
(ROOT / "setup.sh").write_text(create.GUEST_SETUP)
r = subprocess.run(["/bin/bash", "-n", str(ROOT / "setup.sh")], capture_output=True, text=True, timeout=30)
check("the setup script parses", r.returncode == 0, r.stderr)
lines = create.GUEST_SETUP.splitlines()
fetched = [i for i, line in enumerate(lines) if line.startswith("curl ")]
check("each download is checked by its sum on the next line, and none goes to a shell",
      len(fetched) == 2 and all("sha256sum -c" in lines[i + 1] and "|" not in lines[i] for i in fetched), [lines[i:i + 2] for i in fetched])

at = {what: next(i for i, line in enumerate(lines) if what in line) for what in ("enable-linger", "install -y claude-code", "uv-x86_64-unknown-linux-gnu/uvx")}
check("lingering, which starts the account's units, is turned on after claude and uv are installed", at["enable-linger"] > max(at["install -y claude-code"], at["uv-x86_64-unknown-linux-gnu/uvx"]), at)

print(f"\n{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
