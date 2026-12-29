#!/usr/bin/env python3
"""vm/agents.py: run inside a user VM, as the account that runs everything, to make it ready for the member's two agents (docs/user-vm.md).

  python3 vm/agents.py --board NAME [--signins DIR] [--managed-settings DIR]

It takes the keys of `NAME-cos` and `NAME-cos-back` from the VM's sign-ins (`vm/create.py --signins` put them in /etc/stackshot-vm/signins/) to where the agent software reads them
(<XDG state>/salamander/agent-keys/, mode 600), and makes ~/cos/front and ~/cos/back. It refuses, with nothing written, until the member has signed this account in to Claude with
their own claude.ai login, and while a variable or a settings file it checks could run Claude Code on something else (`signed_in`). It starts no agent and signs nobody in. It may be run again (after a rebuild with new
sign-ins too: the keys are replaced). No key is printed. Exit 0, 1 for a refusal or a failure, 2 for a bad call."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from create import GUEST_DIR, SHAPES, SIGNINS, Refused, line_of

# variables that can make Claude Code use something other than the login `claude auth login` made in this account, while `claude auth status` may still say claude.ai
OVERRIDES = re.compile(r"ANTHROPIC_.*|CLAUDE_CODE_USE_.*|.*_FILE_DESCRIPTOR|CLAUDE_CODE_OAUTH_TOKEN|CLAUDE_CODE_OAUTH_REFRESH_TOKEN|CLAUDE_CONFIG_DIR"
                       r"|CLAUDE_SECURESTORAGE_CONFIG_DIR|CLAUDE_CODE_CUSTOM_OAUTH_URL|CLAUDE_CODE_HOST_CREDS_FILE")
LOGIN = "claude auth login --claudeai"
MANAGED = "/etc/claude-code"
# an API key kept in the global config. Claude Code fetches managed settings with it even on a claude.ai login, and `claude auth login --claudeai` removes it
STORED_KEY = "primaryApiKey"


def overriding(values) -> list[str]:
    return sorted(n for n, v in values.items() if v and OVERRIDES.fullmatch(n))


def main_checkout(root: Path) -> list[Path]:
    """The main checkout of the git worktree at `root`, if it is one: there `.git` is a file that names its folder in the main checkout's `.git`"""
    dot = root / ".git"
    if not dot.is_file():
        return []
    gitdir = root / dot.read_text(errors="replace").removeprefix("gitdir:").strip()
    common = gitdir / "commondir"
    return [(gitdir / common.read_text(errors="replace").strip()).resolve().parent] if common.is_file() else []


def project_dirs(folder: Path) -> list[Path]:
    """The folders whose settings Claude Code, started in `folder`, may read: `folder`, each one above it that holds a `.git`, and the main checkout of a worktree among them"""
    found = [folder]
    real = folder.resolve()
    for d in (folder, *folder.parents, real, *real.parents):
        if (d / ".git").exists():
            found += [d, *main_checkout(d)]
    return found


def settings_files(home: Path, managed: Path) -> list[Path]:
    """The account's own (its global config and its copy of the console's managed settings among them), those of an agent started in either agent folder, and the machine's"""
    own = [home / name for name in (".claude.json", ".claude/.config.json", ".claude/settings.json", ".claude/remote-settings.json")]
    agents = [d / ".claude" / name for side in ("front", "back") for d in project_dirs(home / "cos" / side) for name in ("settings.json", "settings.local.json")]
    return list(dict.fromkeys([*own, *agents, managed / "managed-settings.json", *sorted((managed / "managed-settings.d").glob("*.json"))]))


def set_by(path: Path) -> list[str]:
    """What one settings or config file sets that changes what Claude Code runs on or sends: names only, never a value"""
    try:
        text = path.read_text()
        said = json.loads(text) if text.strip() else {}
        return overriding(said.get("env") or {}) + [n for n in ("apiKeyHelper", STORED_KEY) if said.get(n)]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError):
        raise Refused(f"cannot check {path}: it cannot be read as a settings file. Put it right, then run this again") from None


def signed_in(env, files: list[Path]) -> str | None:
    """Refuses unless Claude Code here runs on a claude.ai login. The account's address, if the answer gives one."""
    held = overriding(env)
    if held:
        raise Refused(f"{', '.join(held)} is set here, so the agents would not run on your own Claude sign-in: unset it, then run this again")
    for path in files:
        held = set_by(path)
        if STORED_KEY in held:
            raise Refused(f"{path} holds a stored API key ({STORED_KEY}), which Claude Code would send beside your sign-in: run `{LOGIN}` again, which removes it, "
                          "or take that entry out of the file, then run this again")
        if held:
            raise Refused(f"{path} sets {', '.join(held)}, so the agents would not run on your own Claude sign-in: take it out of that file, then run this again")
    try:
        said = json.loads(subprocess.run(["claude", "auth", "status", "--json"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=dict(env),
                                         cwd="/").stdout)  # not the caller's folder: that project's settings are not the agents'
    except FileNotFoundError:
        raise Refused("claude is not installed for this account") from None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise Refused(f"cannot tell whether this account is signed in to Claude: `claude auth status --json` gave no answer. Sign in with `{LOGIN}`, then run this again") from None
    if not (isinstance(said, dict) and said.get("loggedIn") is True and said.get("authMethod") == "claude.ai"):
        raise Refused(f"this account has no Claude sign-in of yours yet: run `{LOGIN}` here, then run this again")
    email = said.get("email")
    return email if isinstance(email, str) and email.isprintable() else None


def place(path: Path, line: str) -> None:
    """A 0600 file moved over `path`: the final name is never half written."""
    fd, made = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(line + "\n")
        os.replace(made, path)
    finally:
        Path(made).unlink(missing_ok=True)


def prepare(board: str, signins: Path, managed: Path, env) -> None:
    if os.geteuid() == 0:
        raise Refused("run this as the account that runs the agents, not as root")
    names = (f"{board}-cos", f"{board}-cos-back")
    there = sorted(p.name for p in (signins / "agent-keys").glob("*.key"))
    if there != sorted(f"{n}.key" for n in names):
        raise Refused(f"{signins}/agent-keys does not hold the keys of {names[0]} and {names[1]} (it holds: {', '.join(there) or 'nothing this account can see'}): "
                      f"issue them with `vm/keys.py issue` and give the folder to `vm/create.py rebuild --signins`")
    keys = {n: line_of(signins / "agent-keys" / f"{n}.key", SHAPES["agent-keys"]) for n in names}
    url = line_of(signins / "client.url", SHAPES["client.url"]).rstrip("/")
    home = Path(env["HOME"])
    email = signed_in(env, settings_files(home, managed))

    for side in ("front", "back"):
        (home / "cos" / side).mkdir(parents=True, exist_ok=True)
    store = Path(env.get("XDG_STATE_HOME") or home / ".local/state") / "salamander/agent-keys"
    store.mkdir(parents=True, exist_ok=True)
    store.chmod(0o700)
    for name, key in keys.items():
        place(store / f"{name}.key", key)
    if email:
        print(f"signed in to Claude as {email}: check that it is yours")
    print(f"made {home}/cos/front and {home}/cos/back")
    print(f"put the keys of {names[0]} and {names[1]} in {store} (not shown)")
    print("no agent is started. Next, the agent software's install (contrib/member/install.sh of salamander), with your address:")
    print(f"  contrib/member/install.sh --board {board} --email YOUR-ADDRESS --mcp-url {shlex.quote(url + '/mcp')} \\\n"
          f"      --proxy-key-file {GUEST_DIR}/relay.key --tls-cert {GUEST_DIR}/tls.crt --tls-key {GUEST_DIR}/tls.key")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vm/agents.py", description="Make a user VM ready for the member's two agents.")
    ap.add_argument("--board", required=True, help="the member's board: the agents are NAME-cos and NAME-cos-back")
    ap.add_argument("--signins", type=Path, default=Path(GUEST_DIR) / SIGNINS, help="where the VM's sign-ins are (default: %(default)s)")
    ap.add_argument("--managed-settings", type=Path, default=Path(MANAGED), help="the machine's managed Claude Code settings folder (default: %(default)s)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,38}", a.board):
        ap.error("--board takes a board name: lowercase letters, digits and dashes, 39 at most")
    try:
        prepare(a.board, a.signins, a.managed_settings, os.environ)
    except (Refused, OSError) as e:
        print(f"vm/agents: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
