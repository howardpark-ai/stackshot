"""Scenario: vm/agents.py, the step inside a user VM that makes it ready for the member's two agents, run as the command it is against a made-up home, sign-ins folder and `claude`.
No VM is booted and nothing is signed in: the `claude` on PATH is a script here that says what each case sets.

    tests/run-suite vm_agents        -> exit 0 / 1"""
import json, os, pathlib, shutil, stat, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))


ROOT = pathlib.Path(_scratch.mkdtemp(prefix="vmagents-"))
KEYS = {"pat-cos": "ssk_" + "F" * 43, "pat-cos-back": "ssk_" + "B" * 43}
URL = "https://board.example.test/pat"
MINE = {"loggedIn": True, "authMethod": "claude.ai"}

bin_ = ROOT / "bin"; bin_.mkdir()
(bin_ / "claude").write_text('#!/bin/sh\n[ "$*" = "auth status --json" ] || exit 9\nprintf \'%s\' "$SAYS"\n'); (bin_ / "claude").chmod(0o755)


def signins(names=None, mode=0o600):
    """As cloud-init leaves them: the folders open, each file the account's alone."""
    names = names or KEYS
    d = ROOT / "signins"; shutil.rmtree(d, ignore_errors=True); (d / "agent-keys").mkdir(parents=True)
    for path, line in [(d / "client.url", URL + "/"), (d / "client.token", "t" * 43), *((d / "agent-keys" / f"{n}.key", k) for n, k in names.items())]:
        path.write_text(line + "\n"); path.chmod(mode)
    return d


def run(board="pat", says=MINE, extra=None, folder=None, fresh=True):
    home = ROOT / "home"
    if fresh:
        shutil.rmtree(home, ignore_errors=True)
    home.mkdir(exist_ok=True)
    env = {"HOME": str(home), "PATH": f"{bin_}:/usr/bin:/bin", "SAYS": says if isinstance(says, str) else json.dumps(says), **(extra or {})}
    r = subprocess.run([sys.executable, os.path.join(STACK, "vm/agents.py"), "--board", board, "--signins", str(folder or ROOT / "signins")], capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, r.stdout + r.stderr, home


def left(home):
    return sorted(str(p.relative_to(home)) for p in home.rglob("*"))


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


signins()
rc, out, home = run()
store = home / ".local/state/salamander/agent-keys"
check("both folders are made", rc == 0 and (home / "cos/front").is_dir() and (home / "cos/back").is_dir(), (rc, out))
check("both keys are where the agent software reads them", {n: (store / f"{n}.key").read_text().strip() for n in KEYS} == KEYS)
check("the key folder and files are the account's alone", [mode(store), *(mode(store / f"{n}.key") for n in KEYS)] == [0o700, 0o600, 0o600])
check("no temporary file stays", sorted(p.name for p in store.iterdir()) == ["pat-cos-back.key", "pat-cos.key"])
check("no key or token is printed", not any(s in out for s in [*KEYS.values(), "t" * 43]), out)
check("it names the next step, with the board and its address", "install.sh --board pat " in out and f"--mcp-url {URL}/mcp " in out, out)

KEYS = {n: "ssk_" + "N" * 43 for n in KEYS}; signins()
rc, out, home = run(fresh=False)
check("run again after new sign-ins, it replaces the keys", rc == 0 and (store / "pat-cos.key").read_text().strip() == "ssk_" + "N" * 43, (rc, out))

rc, out, home = run(extra={"XDG_STATE_HOME": str(ROOT / "home/state")})
check("XDG_STATE_HOME moves the key folder, as in the agent software's install", rc == 0 and (home / "state/salamander/agent-keys/pat-cos.key").is_file(), (rc, out))


def refused(name, want, **how):
    rc, out, home = run(**how)
    check(f"refused, with nothing written: {name}", rc == 1 and want in out and not left(home) and not any(k in out for k in KEYS.values()), (rc, out, left(home)))


refused("not signed in", "claude auth login", says={"loggedIn": False, "authMethod": "none"})
refused("signed in with an API key", "claude auth login", says={"loggedIn": True, "authMethod": "api_key"})
refused("an answer that is no JSON", "cannot tell", says="Not logged in")
refused("an answer that is no object", "claude auth login", says="[]")
for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CONFIG_DIR"):
    refused(f"{var} is set", var, extra={var: "made-up"})
refused("no claude on PATH", "not installed", extra={"PATH": str(ROOT / "nothing")})
refused("the keys are another board's", "pat-cos", board="sam")
signins(names={"pat-cos": KEYS["pat-cos"]})
refused("one key is missing", "does not hold the keys")
signins(names={**KEYS, "pat-build": "ssk_" + "X" * 43})
refused("a third key", "does not hold the keys")
refused("no sign-ins at all", "does not hold the keys", folder=ROOT / "none")
signins(mode=0o640)
refused("a key file others can read", "owner's alone")
signins(names={**KEYS, "pat-cos": "not-a-key"})
refused("a key file that holds something else", "is not what")
signins()
rc, out, home = run(board="../pat")
check("a board name that is a path is a bad call", rc == 2 and not left(home), (rc, out))

print(f"\n{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
