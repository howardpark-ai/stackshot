#!/usr/bin/env python3
"""vm/agents.py: run inside a user VM, as the account that runs everything, to make it ready for the member's two agents (docs/user-vm.md).

  python3 vm/agents.py --board NAME [--signins DIR]

It takes the keys of `NAME-cos` and `NAME-cos-back` from the VM's sign-ins (`vm/create.py --signins` put them in /etc/stackshot-vm/signins/) to where the agent software reads them
(<XDG state>/salamander/agent-keys/, mode 600), and makes ~/cos/front and ~/cos/back. It refuses, with nothing written, until the member has signed this account in to Claude with
their own claude.ai login, and while a variable is set that would run the agents on anything else. It starts no agent and signs nobody in. It may be run again (after a rebuild with new
sign-ins too: the keys are replaced). No key is printed. Exit 0, 1 for a refusal or a failure, 2 for a bad call."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from create import GUEST_DIR, SHAPES, SIGNINS, Refused, line_of

# each of these makes Claude Code use something other than the login `claude auth login` made in this account
OVERRIDES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CONFIG_DIR")
LOGIN = "claude auth login --claudeai"


def signed_in(env) -> None:
    held = [n for n in OVERRIDES if env.get(n)]
    if held:
        raise Refused(f"{', '.join(held)} is set here, so the agents would not run on your own Claude sign-in: unset it, then run this again")
    try:
        said = json.loads(subprocess.run(["claude", "auth", "status", "--json"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=dict(env)).stdout)
    except FileNotFoundError:
        raise Refused("claude is not installed for this account") from None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        raise Refused(f"cannot tell whether this account is signed in to Claude: `claude auth status --json` gave no answer. Sign in with `{LOGIN}`, then run this again") from None
    if not (isinstance(said, dict) and said.get("loggedIn") is True and said.get("authMethod") == "claude.ai"):
        raise Refused(f"this account has no Claude sign-in of yours yet: run `{LOGIN}` here, then run this again")


def place(path: Path, line: str) -> None:
    """A 0600 file moved over `path`: the final name is never half written."""
    fd, made = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(line + "\n")
        os.replace(made, path)
    finally:
        Path(made).unlink(missing_ok=True)


def prepare(board: str, signins: Path, env) -> None:
    if os.geteuid() == 0:
        raise Refused("run this as the account that runs the agents, not as root")
    names = (f"{board}-cos", f"{board}-cos-back")
    there = sorted(p.name for p in (signins / "agent-keys").glob("*.key"))
    if there != sorted(f"{n}.key" for n in names):
        raise Refused(f"{signins}/agent-keys does not hold the keys of {names[0]} and {names[1]} (it holds: {', '.join(there) or 'nothing this account can see'}): "
                      f"issue them with `vm/keys.py issue` and give the folder to `vm/create.py rebuild --signins`")
    keys = {n: line_of(signins / "agent-keys" / f"{n}.key", SHAPES["agent-keys"]) for n in names}
    url = line_of(signins / "client.url", SHAPES["client.url"]).rstrip("/")
    signed_in(env)

    home = Path(env["HOME"])
    for side in ("front", "back"):
        (home / "cos" / side).mkdir(parents=True, exist_ok=True)
    store = Path(env.get("XDG_STATE_HOME") or home / ".local/state") / "salamander/agent-keys"
    store.mkdir(parents=True, exist_ok=True)
    store.chmod(0o700)
    for name, key in keys.items():
        place(store / f"{name}.key", key)
    print(f"made {home}/cos/front and {home}/cos/back")
    print(f"put the keys of {names[0]} and {names[1]} in {store} (not shown)")
    print("no agent is started. Next, the agent software's install (contrib/member/install.sh of salamander), with your address:")
    print(f"  contrib/member/install.sh --board {board} --email YOUR-ADDRESS --mcp-url {url}/mcp \\\n"
          f"      --proxy-key-file {GUEST_DIR}/relay.key --tls-cert {GUEST_DIR}/tls.crt --tls-key {GUEST_DIR}/tls.key")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vm/agents.py", description="Make a user VM ready for the member's two agents.")
    ap.add_argument("--board", required=True, help="the member's board: the agents are NAME-cos and NAME-cos-back")
    ap.add_argument("--signins", type=Path, default=Path(GUEST_DIR) / SIGNINS, help="where the VM's sign-ins are (default: %(default)s)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,38}", a.board):
        ap.error("--board takes a board name: lowercase letters, digits and dashes, 39 at most")
    try:
        prepare(a.board, a.signins, os.environ)
    except (Refused, OSError) as e:
        print(f"vm/agents: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
