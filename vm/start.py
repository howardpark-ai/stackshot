#!/usr/bin/env python3
"""vm/start.py: run inside a user VM, as the account that runs everything, after vm/agents.py: install the agent software and start the member's two agents (docs/user-vm.md).

  python3 vm/start.py --board NAME --email ADDR --origin https://HOST [--signins DIR] [--guest-dir DIR] [--managed-settings DIR]

In order: `stackshot client install` (the VM's own token, from its sign-ins), salamander (cloned to ~/salamander at a pinned commit when it is not there) and its
`contrib/member/install.sh`, then `sala spawn NAME-cos` and `sala spawn NAME-cos-back`. It refuses, before anything is changed, while an input or something it needs is missing.
It may be run again: an agent whose tmux session is there is not started again, and one whose session holds no
`claude` of its name is reported, left as it is, and makes the exit non-zero. What it ran is in <XDG state>/stackshot-vm/start.log; no key or token is written there or
put on a command line. Exit 0, 1 for a refusal or a failure, 2 for a bad call."""
from __future__ import annotations

import argparse
import datetime
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from agents import MANAGED, settings_files, signed_in
from create import GUEST_DIR, SHAPES, SIGNINS, Refused, line_of

SALAMANDER_URL = "https://github.com/howardpark-ai/salamander"
SALAMANDER_COMMIT = "f6c964ba0ac70dab37ea276157e2e01bbf823424"  # what a first install runs; salamander's own daily timer moves it forward from there
PROGRAMS = ("tmux", "python3", "git", "claude", "uv", "ttyd", "caddy")
STEP_WAIT = 900
UP_WAIT = 10  # seconds for claude's session file to follow a spawn
EMAIL = r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+"  # the two shapes salamander's install takes
ORIGIN = r"https://[A-Za-z0-9.-]+(:[0-9]+)?"


class Log:
    """What is printed goes to the log too, with each secret this step knows replaced."""

    def __init__(self, path: Path, secrets: list[str]):
        self.path, self.secrets = path, secrets
        self.file = os.fdopen(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a")

    def say(self, text: str) -> None:
        for secret in self.secrets:
            text = text.replace(secret, "[secret]")
        print(text, flush=True)
        self.file.write(f"{datetime.datetime.now().astimezone().isoformat(timespec='seconds')} {text}\n")
        self.file.flush()

    def run(self, argv: list, env: dict, drop: tuple[str, ...] = ()) -> None:
        argv = [str(a) for a in argv]
        self.say("run: " + " ".join(argv))
        try:
            r = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=STEP_WAIT)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Refused(f"{argv[0]} did not run to its end ({type(e).__name__}); see {self.path}") from None
        for line in r.stdout.splitlines():
            if not (drop and line.startswith(drop)):
                self.say("  " + line)
        if r.returncode:
            raise Refused(f"{' '.join(argv[:3])} failed ({r.returncode}); put right what it says above ({self.path}), then run this again")


def has_session(name: str, env: dict) -> bool:
    return subprocess.run(["tmux", "has-session", "-t", f"={name}"], env=env, capture_output=True, timeout=60).returncode == 0


def is_up(name: str, env: dict, sessions: Path) -> bool:
    """A `claude` runs under a pane of the tmux session, and its session file carries the agent's name: salamander's spawn gives it that name once claude is at its prompt"""
    r = subprocess.run(["tmux", "list-panes", "-s", "-t", f"={name}:", "-F", "#{pane_pid}"], env=env, capture_output=True, text=True, timeout=60)
    panes = {int(p) for p in r.stdout.split() if p.isdigit()} if r.returncode == 0 else set()
    parents, claudes = {}, []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                comm, rest = (entry / "stat").read_text(errors="replace").split("(", 1)[1].rsplit(")", 1)
                parents[int(entry.name)] = int(rest.split()[1])
            except (OSError, ValueError, IndexError):
                continue
            if comm == "claude":
                claudes.append(int(entry.name))
    for pid in claudes:
        above = pid
        while above > 1 and above not in panes:
            above = parents.get(above, 0)
        if above in panes:
            try:
                if json.loads((sessions / f"{pid}.json").read_text()).get("name") == name:
                    return True
            except (OSError, ValueError, AttributeError):
                pass
    return False


def fetch_salamander(home: Path, log: Log, env: dict) -> Path:
    """~/salamander as it is, or a clone at the pinned commit that takes its name only when it is whole"""
    root = home / "salamander"
    if not (root / "contrib/member/install.sh").is_file():
        if os.path.lexists(root):
            raise Refused(f"{root} is there and holds no contrib/member/install.sh: move it away, then run this again")
        part = home / ".salamander.part"
        shutil.rmtree(part, ignore_errors=True)
        try:
            log.run(["git", "clone", "--quiet", SALAMANDER_URL, part], env)
            log.run(["git", "-C", part, "reset", "--quiet", "--hard", SALAMANDER_COMMIT], env)  # the branch stays, so the update timer can move it
            part.rename(root)
        finally:
            shutil.rmtree(part, ignore_errors=True)
    return root


def keep_across_restarts(home: Path, root: Path, env: dict, log: Log) -> None:
    """The tmux server in the user's service manager (so it outlives this login), and salamander's restore at start. The member install turns neither on."""
    units = Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "systemd/user"
    units.mkdir(parents=True, exist_ok=True)
    for unit in ("tmux.service", "sala-restore.service"):
        if not os.path.lexists(units / unit):
            (units / unit).symlink_to(root / "contrib/member/systemd" / unit)
    log.run(["systemctl", "--user", "daemon-reload"], env)
    log.run(["systemctl", "--user", "enable", "--now", "tmux.service"], env)
    log.run(["systemctl", "--user", "enable", "sala-restore.service"], env)


def start(a: argparse.Namespace, environ) -> None:
    if os.geteuid() == 0:
        raise Refused("run this as the account that runs the agents, not as root")
    home = Path(environ["HOME"])
    env = {**environ, "PATH": f"{home}/.local/bin:{environ.get('PATH', os.defpath)}"}
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")

    # every refusal comes before the first change
    missing = [p for p in PROGRAMS if not shutil.which(p, path=env["PATH"])]
    if missing:
        raise Refused(f"not installed: {', '.join(missing)}. The VM's first boot installs them: see /var/log/cloud-init-output.log")
    stackshot = home / "stackshot/bin/stackshot"
    if not stackshot.is_file():
        raise Refused(f"no stackshot checkout at {home}/stackshot: `git clone https://github.com/howardpark-ai/stackshot {home}/stackshot`, then run this again")
    token = a.signins / "client.token"
    url = line_of(a.signins / "client.url", SHAPES["client.url"]).rstrip("/")
    secrets = [line_of(token, SHAPES["client.token"])]
    files = {name: a.guest_dir.absolute() / name for name in ("relay.key", "tls.crt", "tls.key")}
    for path in files.values():
        if not (path.is_file() and path.stat().st_size and os.access(path, os.R_OK)):
            raise Refused(f"{path} is missing, empty or not readable by this account: `vm/create.py` puts it in the VM")
    secrets += [line for line in files["relay.key"].read_text(errors="replace").split() if line]
    names = (f"{a.board}-cos", f"{a.board}-cos-back")
    state = Path(env.get("XDG_STATE_HOME") or home / ".local/state")
    for name in names:
        key = state / "salamander/agent-keys" / f"{name}.key"
        if not key.is_file():
            raise Refused(f"{key} is not there: run `python3 vm/agents.py --board {a.board}` first")
        secrets.append(line_of(key, SHAPES["agent-keys"]))
    signed_in(env, settings_files(home, a.managed_settings))

    (state / "stackshot-vm").mkdir(parents=True, exist_ok=True)
    log = Log(state / "stackshot-vm/start.log", secrets)
    with log.file:
        try:
            fcntl.flock(log.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused("another vm/start.py is running for this account; run this again when it has ended") from None
        try:
            # client install prints a diff of the account's Claude Code settings, which may hold anything: those lines are left out
            log.run([stackshot, "client", "install", "--url", url, "--token-file", token.absolute()], env, drop=("+", "-", "@@", " "))
            root = fetch_salamander(home, log, env)
            log.run([root / "contrib/member/install.sh", "--board", a.board, "--email", a.email, "--origin", a.origin, "--proxy-key-file", files["relay.key"],
                     "--tls-cert", files["tls.crt"], "--tls-key", files["tls.key"], "--mcp-url", f"{url}/mcp"], env)
            keep_across_restarts(home, root, env, log)
            sessions = Path(env.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "sessions"
            down = []
            for side, name in zip(("front", "back"), names, strict=True):
                if has_session(name, env):
                    if is_up(name, env, sessions):
                        log.say(f"{name}: up already, so none is started (look: tmux attach -t ={name})")
                    else:  # not ended here: it may hold a question for the member, or what a person is doing
                        log.say(f"{name}: NOT up: its tmux session is there with no claude of that name in it. Look (tmux attach -t ={name}); answer it, or end it "
                                f"(tmux kill-session -t ={name}) and run this again")
                        down.append(name)
                    continue
                # nobody sits at the first start: Claude Code's onboarding and its trust question for this folder are answered ahead
                log.run(["python3", "-I", root / "contrib/member/settings.py", "--first-run", home / ".claude.json", home / "cos" / side], env)
                log.run([home / ".local/bin/sala", "spawn", name], env)
                if not has_session(name, env):
                    raise Refused(f"`sala spawn {name}` ended well but there is no tmux session {name}; see {log.path}")
                end = time.monotonic() + UP_WAIT
                while not is_up(name, env, sessions):
                    if time.monotonic() > end:
                        raise Refused(f"`sala spawn {name}` ended well but {name} is not up: look with tmux attach -t ={name}; see {log.path}")
                    time.sleep(0.5)
                log.say(f"{name}: started")
            if down:
                raise Refused(f"not up: {', '.join(down)} (see above, and {log.path})")
        except (Refused, OSError) as e:
            log.say(f"stopped: {e}")
            raise
        log.say(f"done: {names[0]} and {names[1]}. This log: {log.path}")


def shaped(pattern: str, what: str):
    def read(value: str) -> str:
        if not re.fullmatch(pattern, value):
            raise argparse.ArgumentTypeError(f"not {what}")
        return value
    return read


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vm/start.py", description="Install the agent software in a user VM and start the member's two agents.")
    ap.add_argument("--board", required=True, type=shaped(r"[a-z0-9][a-z0-9-]{0,38}", "a board name: lowercase letters, digits and dashes, 39 at most"),
                    help="the member's board: the agents are NAME-cos and NAME-cos-back")
    ap.add_argument("--email", required=True, type=shaped(EMAIL, "one e-mail address"), help="the member's address: the only one the VM's web page lets in")
    ap.add_argument("--origin", required=True, type=shaped(ORIGIN, "https://HOST"), help="the address the member's browser opens")
    ap.add_argument("--signins", type=Path, default=Path(GUEST_DIR) / SIGNINS, help="where the VM's sign-ins are (default: %(default)s)")
    ap.add_argument("--guest-dir", type=Path, default=Path(GUEST_DIR), help="where the VM's relay key and certificate are (default: %(default)s)")
    ap.add_argument("--managed-settings", type=Path, default=Path(MANAGED), help="the machine's managed Claude Code settings folder (default: %(default)s)")
    try:
        start(ap.parse_args(argv), os.environ)
    except (Refused, OSError) as e:
        print(f"vm/start: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
