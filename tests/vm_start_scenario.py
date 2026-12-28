"""Scenario: vm/start.py, the step inside a user VM that installs the agent software and starts the member's two agents, run as the command it is against a made-up home
and stand-ins for every program it starts (`claude`, `sala`, `stackshot`, salamander's install, `git`, `tmux`, `systemctl`). No VM is booted and nothing is downloaded.
Also the first boot's setup script that vm/create.py gives a guest, as far as it can be read without a guest.

    tests/run-suite vm_start        -> exit 0 / 1"""
import json, os, pathlib, shutil, stat, subprocess, sys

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


def machine():
    """a fresh guest: what cloud-init left, and what vm/agents.py put in the home"""
    for d in (HOME, BIN, GUEST, ROOT / "repo", ROOT / "tmux", ROOT / "managed"):
        shutil.rmtree(d, ignore_errors=True)
    CALLS.write_text("")
    (ROOT / "tmux").mkdir()
    for name in ("uv", "ttyd", "caddy", "systemctl"):
        script(BIN / name, "")
    script(BIN / "claude", "print(os.environ.get('SAYS', ''))")
    script(BIN / "tmux", "sys.exit(0 if (ROOT / 'tmux' / args[-1].lstrip('=')).exists() else 1)")
    script(BIN / "git", "if args[0] == 'clone':\n    shutil.copytree(ROOT / 'repo', args[-1])")
    (BIN / "python3").symlink_to(sys.executable)
    # what `git clone` gives: salamander's install puts `sala` in ~/.local/bin, and `sala spawn` makes a tmux session of the name. Both print a secret, as a careless one would
    script(ROOT / "repo/contrib/member/install.sh",
           f"sala = pathlib.Path(os.environ['HOME']) / '.local/bin/sala'\nsala.parent.mkdir(parents=True, exist_ok=True)\nshutil.copy(ROOT / 'sala', sala)\nprint('key is {RELAY}')\n"
           "sys.exit(int(os.environ.get('INSTALL_RC', '0')))")
    script(ROOT / "sala", "(ROOT / 'tmux' / args[1]).touch()")
    (ROOT / "repo/contrib/member/settings.py").write_text(f"import json, sys\nopen({str(CALLS)!r}, 'a').write(json.dumps(['settings.py', *sys.argv[1:]]) + '\\n')\n")
    script(HOME / "stackshot/bin/stackshot", f"print('token -> (not shown)')\nprint('+  \"OTHER_TOOL_KEY\": \"from-the-settings-diff\"')\nprint('and {TOKEN}')")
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
        if c[0] in ("claude", "uv", "ttyd", "caddy") or c[:2] == ["tmux", "has-session"]:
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
check("client install takes the token by its file", by["stackshot"] == ["client", "install", "--url", URL, "--token-file", str(GUEST / "signins/client.token")], by["stackshot"])
given = dict(zip(by["install.sh"][::2], by["install.sh"][1::2], strict=True))
check("the member install gets the given address, the browser's address, the board's and the VM's three files",
      given == {"--board": "pat", "--email": "pat@example.test", "--origin": "https://pat.example.test", "--mcp-url": URL + "/mcp", "--proxy-key-file": str(GUEST / "relay.key"),
                "--tls-cert": str(GUEST / "tls.crt"), "--tls-key": str(GUEST / "tls.key")}, given)
check("salamander is put at the pinned commit", any(c[0] == "git" and c[-1] == "f6c964ba0ac70dab37ea276157e2e01bbf823424" and "reset" in c for c in calls), calls)
check("the tmux server and the restore at start are turned on", ["systemctl", "--user", "enable", "--now", "tmux.service"] in calls and ["systemctl", "--user", "enable", "sala-restore.service"] in calls, calls)
log = HOME / ".local/state/stackshot-vm/start.log"
text = log.read_text()
secrets = [TOKEN, RELAY, *KEYS.values()]
check("there is a log, the account's alone", "done: pat-cos and pat-cos-back" in text and stat.S_IMODE(log.stat().st_mode) == 0o600, text)
check("no secret is on a command line, printed or logged", not any(s in out or s in text or s in json.dumps(calls) for s in secrets), (out, calls))
check("the settings diff of client install is not kept", "from-the-settings-diff" not in out + text, out)

rc, out, calls = run()
check("run again: no second agent, no second clone", rc == 0 and steps(calls) == ["client-install", "member-install"] and out.count("is there already") == 2, (rc, out, steps(calls)))
(ROOT / "tmux/pat-cos-back").unlink()
rc, out, calls = run()
check("run again with one agent gone: that one alone is started", rc == 0 and [s for s in steps(calls) if s.startswith("sala")] == ["sala spawn pat-cos-back"], (rc, out, steps(calls)))

machine()
rc, out, calls = run(extra={"INSTALL_RC": "2"})
check("a failed install starts no agent and is logged", rc == 1 and not any(c[0] == "sala" for c in calls) and "stopped:" in (HOME / ".local/state/stackshot-vm/start.log").read_text(), (rc, out))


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

print(f"\n{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
