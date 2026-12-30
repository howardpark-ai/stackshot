#!/usr/bin/env python3
"""vm/agents.py: run inside a user VM, as the account that runs everything, to make it ready for the member's two agents (docs/user-vm.md).

  python3 vm/agents.py --board NAME [--bedrock-profile NAME --bedrock-region REGION] [--signins DIR] [--managed-settings DIR]

It takes the keys of `NAME-cos` and `NAME-cos-back` from the VM's sign-ins (`vm/create.py --signins` put them in /etc/stackshot-vm/signins/) to where the agent software reads them
(<XDG state>/salamander/agent-keys/, mode 600), and makes ~/cos/front and ~/cos/back. It refuses, with nothing written, until the member has signed this account in to Claude with
their own claude.ai login, and while a variable or a settings file it checks could run Claude Code on something else (`signed_in`). It starts no agent and signs nobody in. It may be run again (after a rebuild with new
sign-ins too: the keys are replaced). No key is printed.

With `--bedrock-profile` and `--bedrock-region` the agents are paid through Amazon Bedrock instead: no claude.ai login is asked for, `~/.aws/credentials` has to hold that
profile (only its header line is looked for), and every `AWS_*` variable is refused too. Exit 0, 1 for a refusal or a failure, 2 for a bad call."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from create import GUEST_DIR, SHAPES, SIGNINS, Refused, line_of

# variables that can make Claude Code use something other than the login `claude auth login` made in this account, while `claude auth status` may still say claude.ai
OVERRIDES = re.compile(r"ANTHROPIC_.*|CLAUDE_CODE_USE_.*|.*_FILE_DESCRIPTOR|CLAUDE_CODE_OAUTH_TOKEN|CLAUDE_CODE_OAUTH_REFRESH_TOKEN|CLAUDE_CONFIG_DIR"
                       r"|CLAUDE_SECURESTORAGE_CONFIG_DIR|CLAUDE_CODE_CUSTOM_OAUTH_URL|CLAUDE_CODE_HOST_CREDS_FILE")
LOGIN = "claude auth login --claudeai"
MANAGED = "/etc/claude-code"
# an API key kept in the global config. Claude Code fetches managed settings with it even on a claude.ai login, and `claude auth login --claudeai` removes it
STORED_KEY = "primaryApiKey"
# with Bedrock: what could put Claude Code on an AWS key, region or endpoint other than the named profile's
AWS_OVERRIDES = re.compile(r"AWS_.*|CLAUDE_CODE_SKIP_BEDROCK_AUTH")
AWS_COMMANDS = ("awsAuthRefresh", "awsCredentialExport")  # settings that run a command for AWS credentials
NO_HOOKS = ("disableAllHooks", "allowManagedHooksOnly")  # the daily stop of an agent paid through Bedrock is a hook in the account's settings; either stops it
STRICT_PLUGINS = "strictPluginOnlyCustomization"  # managed; stops the account's hooks when it is true or its list holds "hooks"
HOOKLESS_ENV = ("CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SAFE_MODE", "CLAUDE_CODE_RESTRICTED")  # bare, safe and restricted mode: Claude Code runs no hook of the account's settings
PROFILE = r"(?!(?i:.*admin))[A-Za-z0-9._+-]+"  # what salamander's bedrock lane takes
REGION = r"[a-z]{2}(-[a-z]+)+-[0-9]+"


class Bedrock(NamedTuple):
    """The member's own AWS profile and the region the models are called in"""
    profile: str
    region: str


def overriding(values, bedrock: Bedrock | None = None) -> list[str]:
    return sorted(n for n, v in values.items() if v and (OVERRIDES.fullmatch(n) or bedrock and (AWS_OVERRIDES.fullmatch(n) or n in HOOKLESS_ENV)))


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


def set_by(path: Path, bedrock: Bedrock | None = None) -> list[str]:
    """What one settings or config file sets that changes what Claude Code runs on or sends: names only, never a value"""
    try:
        text = path.read_text()
        said = json.loads(text) if text.strip() else {}
        keys = ("apiKeyHelper", STORED_KEY, *((*AWS_COMMANDS, *NO_HOOKS) if bedrock else ()))
        locked = said.get(STRICT_PLUGINS) if bedrock else None
        hooks_locked = locked is True or isinstance(locked, list) and "hooks" in locked
        return overriding(said.get("env") or {}, bedrock) + [n for n in keys if said.get(n)] + ([STRICT_PLUGINS] if hooks_locked else [])
    except FileNotFoundError:
        return []
    except (OSError, ValueError, AttributeError):
        raise Refused(f"cannot check {path}: it cannot be read as a settings file. Put it right, then run this again") from None


def own_profile(home: Path, profile: str) -> None:
    """Refuses unless the account's own AWS credentials file, closed to others, has the profile. No key in it is kept or shown."""
    path = home / ".aws/credentials"
    try:
        mode = path.stat().st_mode
        there = f"[{profile}]" in path.read_text(errors="replace").split("\n")
    except OSError:
        there = False
    if not there:
        raise Refused(f"{path} holds no [{profile}] profile this account can read: put this VM's own Bedrock key there, then run this again")
    if mode & 0o077:
        raise Refused(f"{path} is open to other accounts: `chmod 600 {path}`, then run this again")


def signed_in(env, files: list[Path], bedrock: Bedrock | None = None) -> str | None:
    """Refuses unless Claude Code here runs on a claude.ai login, or, with `bedrock`, unless nothing would take it off that profile. The login's address, if the answer gives one."""
    runs_on = "this VM's Bedrock profile" if bedrock else "your own Claude sign-in"
    held = overriding(env, bedrock)
    off = [n for n in held if n in HOOKLESS_ENV]
    if off:
        raise Refused(f"{', '.join(off)} is set here, which turns the daily stop off: unset it, then run this again")
    if held:
        raise Refused(f"{', '.join(held)} is set here, so the agents would not run on {runs_on}: unset it, then run this again")
    for path in files:
        held = set_by(path, bedrock)
        if STORED_KEY in held:
            fix = "take that entry out of the file" if bedrock else f"run `{LOGIN}` again, which removes it, or take that entry out of the file"
            raise Refused(f"{path} holds a stored API key ({STORED_KEY}), which Claude Code would send beside {runs_on}: {fix}, then run this again")
        off = [n for n in held if n in (*NO_HOOKS, STRICT_PLUGINS, *HOOKLESS_ENV)]
        if off:
            raise Refused(f"{path} sets {', '.join(off)}, which turns the daily stop off: take it out of that file, then run this again")
        if held:
            raise Refused(f"{path} sets {', '.join(held)}, so the agents would not run on {runs_on}: take it out of that file, then run this again")
    if bedrock:
        own_profile(Path(env["HOME"]), bedrock.profile)
        return None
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


def shaped(pattern: str, what: str):
    def read(value: str) -> str:
        if not re.fullmatch(pattern, value):
            raise argparse.ArgumentTypeError(f"not {what}")
        return value
    return read


def bedrock_options(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--bedrock-profile", type=shaped(PROFILE, "a profile name of letters, digits and . _ + - that is no administrator's"),
                    help="pay through Amazon Bedrock with this profile of ~/.aws/credentials, in place of a claude.ai sign-in")
    ap.add_argument("--bedrock-region", type=shaped(REGION, "an AWS region"), help="the AWS region the models are called in")


def bedrock_of(ap: argparse.ArgumentParser, a: argparse.Namespace) -> Bedrock | None:
    if bool(a.bedrock_profile) != bool(a.bedrock_region):
        ap.error("--bedrock-profile and --bedrock-region go together")
    return Bedrock(a.bedrock_profile, a.bedrock_region) if a.bedrock_profile else None


def prepare(board: str, signins: Path, managed: Path, env, bedrock: Bedrock | None = None) -> None:
    if os.geteuid() == 0:
        raise Refused("run this as the account that runs the agents, not as root")
    names = (f"{board}-cos", f"{board}-cos-back")
    there = sorted(p.name for p in (signins / "agent-keys").glob("*.key"))
    if there != sorted(f"{n}.key" for n in names):
        raise Refused(f"{signins}/agent-keys does not hold the keys of {names[0]} and {names[1]} (it holds: {', '.join(there) or 'nothing this account can see'}): "
                      f"issue them with `vm/keys.py issue` and give the folder to `vm/create.py rebuild --signins`")
    keys = {n: line_of(signins / "agent-keys" / f"{n}.key", SHAPES["agent-keys"]) for n in names}
    line_of(signins / "client.url", SHAPES["client.url"])
    home = Path(env["HOME"])
    email = signed_in(env, settings_files(home, managed), bedrock)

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
    print("no agent is started. Next, with your own address and the address your browser opens:")
    paid = f" --bedrock-profile {bedrock.profile} --bedrock-region {bedrock.region} --daily-model-usd USD --model-day-start HH:MM+HH:MM" if bedrock else ""
    print(f"  python3 vm/start.py --board {board} --email YOUR-ADDRESS --origin https://HOST{paid}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vm/agents.py", description="Make a user VM ready for the member's two agents.")
    ap.add_argument("--board", required=True, help="the member's board: the agents are NAME-cos and NAME-cos-back")
    bedrock_options(ap)
    ap.add_argument("--signins", type=Path, default=Path(GUEST_DIR) / SIGNINS, help="where the VM's sign-ins are (default: %(default)s)")
    ap.add_argument("--managed-settings", type=Path, default=Path(MANAGED), help="the machine's managed Claude Code settings folder (default: %(default)s)")
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,38}", a.board):
        ap.error("--board takes a board name: lowercase letters, digits and dashes, 39 at most")
    bedrock = bedrock_of(ap, a)
    try:
        prepare(a.board, a.signins, a.managed_settings, os.environ, bedrock)
    except (Refused, OSError) as e:
        print(f"vm/agents: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
