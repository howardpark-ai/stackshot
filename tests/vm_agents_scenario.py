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
(bin_ / "claude").write_text('#!/bin/sh\n[ "$*" = "auth status --json" ] || exit 9\n[ -f project-marker ] && SAYS=\'{"loggedIn": true, "authMethod": "api_key_helper"}\'\nprintf \'%s\' "$SAYS"\n'); (bin_ / "claude").chmod(0o755)


def signins(names=None, mode=0o600):
    """As cloud-init leaves them: the folders open, each file the account's alone."""
    names = names or KEYS
    d = ROOT / "signins"; shutil.rmtree(d, ignore_errors=True); (d / "agent-keys").mkdir(parents=True)
    for path, line in [(d / "client.url", URL + "/"), (d / "client.token", "t" * 43), *((d / "agent-keys" / f"{n}.key", k) for n, k in names.items())]:
        path.write_text(line + "\n"); path.chmod(mode)
    return d


def run(board="pat", says=MINE, extra=None, folder=None, fresh=True, files=None, cwd=None, args=()):
    home = ROOT / "home"
    if fresh:
        shutil.rmtree(home, ignore_errors=True)
    home.mkdir(exist_ok=True)
    managed = ROOT / "managed"; shutil.rmtree(managed, ignore_errors=True)
    for above in (".git", ".claude", "main", "real"):  # what a case put above the home ("../...")
        if fresh:
            shutil.rmtree(ROOT / above, ignore_errors=True)
    for rel, text in (files or {}).items():  # "managed/..." is the machine's folder, anything else is under the home
        path = (ROOT if rel.startswith("managed/") else home) / rel
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text)
    env = {"HOME": str(home), "PATH": f"{bin_}:/usr/bin:/bin", "SAYS": says if isinstance(says, str) else json.dumps(says), **(extra or {})}
    r = subprocess.run([sys.executable, os.path.join(STACK, "vm/agents.py"), "--board", board, "--signins", str(folder or ROOT / "signins"), "--managed-settings", str(managed), *args],capture_output=True, text=True, env=env, timeout=60, cwd=cwd)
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
check("it names the next step, with the board", "vm/start.py --board pat --email " in out, out)

KEYS = {n: "ssk_" + "N" * 43 for n in KEYS}; signins()
rc, out, home = run(fresh=False)
check("run again after new sign-ins, it replaces the keys", rc == 0 and (store / "pat-cos.key").read_text().strip() == "ssk_" + "N" * 43, (rc, out))

rc, out, home = run(extra={"XDG_STATE_HOME": str(ROOT / "home/state")})
check("XDG_STATE_HOME moves the key folder, as in the agent software's install", rc == 0 and (home / "state/salamander/agent-keys/pat-cos.key").is_file(), (rc, out))


def refused(name, want, **how):
    rc, out, home = run(**how)
    put = {str(q) for rel in how.get("files") or {} if not rel.startswith("managed/") for q in (pathlib.Path(rel), *pathlib.Path(rel).parents)} - {"."}
    wrote = sorted(set(left(home)) - put)
    check(f"refused, with nothing written: {name}", rc == 1 and want in out and not wrote and "made-up" not in out and not any(k in out for k in KEYS.values()), (rc, out, wrote))


refused("not signed in", "claude auth login", says={"loggedIn": False, "authMethod": "none"})
refused("signed in with an API key", "claude auth login", says={"loggedIn": True, "authMethod": "api_key"})
refused("an answer that is no JSON", "cannot tell", says="Not logged in")
refused("an answer that is no object", "claude auth login", says="[]")
for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CONFIG_DIR"):
    refused(f"{var} is set", var, extra={var: "made-up"})
for var in ("ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS", "ANTHROPIC_UNIX_SOCKET", "ANTHROPIC_MODEL", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN",
            "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR", "CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR",
            "CLAUDE_SECURESTORAGE_CONFIG_DIR", "CLAUDE_CODE_CUSTOM_OAUTH_URL", "CLAUDE_CODE_HOST_CREDS_FILE"):
    refused(f"{var} is set", var, extra={var: "made-up"})

SET = json.dumps({"env": {"ANTHROPIC_BASE_URL": "made-up"}})
for rel in (".claude.json", ".claude/.config.json", ".claude/remote-settings.json", ".claude/settings.json", "cos/front/.claude/settings.json", "cos/front/.claude/settings.local.json", "cos/back/.claude/settings.json",
            "cos/back/.claude/settings.local.json", "managed/managed-settings.json", "managed/managed-settings.d/10-x.json"):
    refused(f"{rel} sets a variable", "sets ANTHROPIC_BASE_URL", files={rel: SET})
for var in ("ANTHROPIC_CUSTOM_HEADERS", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_OAUTH_REFRESH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR",
            "CLAUDE_SECURESTORAGE_CONFIG_DIR", "CLAUDE_CODE_CUSTOM_OAUTH_URL", "CLAUDE_CODE_HOST_CREDS_FILE"):
    refused(f"the settings env block sets {var}", f"sets {var}", files={".claude/settings.json": json.dumps({"env": {var: "made-up"}})})
refused("a settings file names a key helper", "sets apiKeyHelper", files={"cos/back/.claude/settings.json": json.dumps({"apiKeyHelper": "made-up"})})
for rel in (".claude.json", ".claude/.config.json"):
    refused(f"{rel} holds a stored API key", "stored API key (primaryApiKey)", files={rel: json.dumps({"primaryApiKey": "made-up"})})
rc, out, home = run(files={".claude.json": json.dumps({"hasCompletedOnboarding": True, "oauthAccount": {"emailAddress": "made-up"}, "projects": {}})})
check("the global config a claude.ai sign-in leaves passes", rc == 0, (rc, out))
refused("a global config that is no JSON", "cannot check", files={".claude.json": "{made-up"})
# Claude Code, started in an agent folder, also reads the settings of a repository it is in, and of a worktree's main checkout
for repo, top in (("cos", "cos/"), ("the home", ""), ("a folder above the home", "../")):
    for name in ("settings.json", "settings.local.json"):
        refused(f"{name} at the root of {repo}, a repository", "sets ANTHROPIC_BASE_URL", files={f"{top}.git/HEAD": "x", f"{top}.claude/{name}": SET})
refused("settings in the main checkout of an agent folder's worktree", "sets ANTHROPIC_BASE_URL",
        files={"cos/front/.git": "gitdir: ../../../main/.git/worktrees/front\n", "../main/.git/worktrees/front/commondir": "../..\n", "../main/.claude/settings.local.json": SET})
shutil.rmtree(ROOT / "home", ignore_errors=True)
for d in ("home/cos", "real/front", "real/.git", "real/.claude"):
    (ROOT / d).mkdir(parents=True, exist_ok=True)
(ROOT / "real/.claude/settings.local.json").write_text(SET); (ROOT / "home/cos/front").symlink_to(ROOT / "real/front")
rc, out, home = run(fresh=False)
check("refused: a linked agent folder inside a repository that sets one", rc == 1 and "sets ANTHROPIC_BASE_URL" in out, (rc, out))
rc, out, home = run(files={"cos/.claude/settings.local.json": SET})
check("a folder above the agents' that is no repository is not read, so it passes", rc == 0, (rc, out))
(ROOT / "caller").mkdir(); (ROOT / "caller/project-marker").write_text("")
rc, out, home = run(cwd=ROOT / "caller")
check("the project it is run from does not decide the sign-in", rc == 0, (rc, out))
refused("a settings file that is no JSON", "cannot check", files={".claude/settings.json": "{made-up"})
rc, out, home = run(files={".claude/settings.json": json.dumps({"env": {"EDITOR": "vi", "ANTHROPIC_API_KEY": ""}, "model": "x"})})
check("settings that change nothing Claude Code runs on pass", rc == 0, (rc, out))

rc, out, home = run(says={**MINE, "email": "pat@example.test", "token": "made-up"})
check("the signed-in address is printed to be checked, and nothing else of the answer", rc == 0 and "pat@example.test" in out and "made-up" not in out, (rc, out))
rc, out, home = run()
check("with no address in the answer it says nothing of one", rc == 0 and "signed in to Claude as" not in out, (rc, out))

refused("no claude on PATH","not installed", extra={"PATH": str(ROOT / "nothing")})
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

# paid through Amazon Bedrock: a made-up credentials file in the made-up home, and no claude.ai sign-in
signins()
SECRET = "made-up-aws-secret"
CREDS = f"[member]\naws_access_key_id = made-up-id\naws_secret_access_key = {SECRET}\n"
BEDROCK = ("--bedrock-profile", "member", "--bedrock-region", "us-east-1")
NOBODY = {"loggedIn": False, "authMethod": "none"}


def closed(path, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(CREDS); path.chmod(mode)


def bedrock(args=BEDROCK, mode=0o600, **how):
    home = ROOT / "home"
    shutil.rmtree(home, ignore_errors=True); home.mkdir()
    if mode is not None:
        closed(home / ".aws/credentials", mode)
    return run(says=NOBODY, args=args, fresh=False, **how)


rc, out, home = bedrock()
check("with Bedrock no claude.ai sign-in is needed", rc == 0 and (home / ".local/state/salamander/agent-keys/pat-cos.key").is_file(), (rc, out))
check("the next step carries the Bedrock options", "--bedrock-profile member --bedrock-region us-east-1 --daily-model-usd USD --model-day-start HH:MM+HH:MM" in out, out)
check("the AWS key is not printed or copied", SECRET not in out and [str(p.relative_to(home)) for p in home.rglob("*") if p.is_file() and SECRET in p.read_text()] == [".aws/credentials"], out)


def bedrock_refused(name, want, rc_want=1, **how):
    rc, out, home = bedrock(**how)
    check(f"with Bedrock, refused with nothing written: {name}", rc == rc_want and want in out and not (home / ".local").exists() and SECRET not in out, (rc, out))


bedrock_refused("no credentials file", "holds no [member] profile", mode=None)
bedrock_refused("another profile only", "holds no [other] profile", args=("--bedrock-profile", "other", "--bedrock-region", "us-east-1"))
bedrock_refused("a credentials file others can read", "open to other accounts", mode=0o640)
for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_BEDROCK_BASE_URL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "AWS_ACCESS_KEY_ID", "AWS_BEARER_TOKEN_BEDROCK",
            "AWS_PROFILE", "AWS_SHARED_CREDENTIALS_FILE", "CLAUDE_CODE_SKIP_BEDROCK_AUTH"):
    bedrock_refused(f"{var} is set", f"{var} is set here", extra={var: "made-up"})
    if var.startswith("AWS_"):
        bedrock_refused(f"settings set {var}", f"sets {var}", files={".claude/settings.json": json.dumps({"env": {var: "made-up"}})})
for key in ("awsAuthRefresh", "awsCredentialExport", "apiKeyHelper"):
    bedrock_refused(f"settings name {key}", f"sets {key}", files={".claude/settings.json": json.dumps({key: "made-up"})})
bedrock_refused("hooks turned off, and the daily stop with them", "disableAllHooks, which turns the daily stop off", files={".claude/settings.json": json.dumps({"disableAllHooks": True})})
bedrock_refused("hooks turned off for the back agent", "disableAllHooks", files={"cos/back/.claude/settings.local.json": json.dumps({"disableAllHooks": True})})
bedrock_refused("only managed hooks run, so the daily stop would not", "allowManagedHooksOnly, which turns the daily stop off", files={"managed/managed-settings.json": json.dumps({"allowManagedHooksOnly": True})})
rc, out, home = run(files={"managed/managed-settings.json": json.dumps({"allowManagedHooksOnly": True})})
check("without Bedrock only managed hooks may run", rc == 0, (rc, out))
rc, out, home = run(files={".claude/settings.json": json.dumps({"disableAllHooks": True})})
check("without Bedrock hooks may be off", rc == 0, (rc, out))
rc, out, home = bedrock(files={".claude/settings.json": json.dumps({"disableAllHooks": False})})
check("with Bedrock hooks named as on pass", rc == 0, (rc, out))
STRICT = "strictPluginOnlyCustomization"
for what, value in (("everything", True), ("hooks among others", ["skills", "hooks"])):
    bedrock_refused(f"managed settings lock {what} to plugins", f"{STRICT}, which turns the daily stop off", files={"managed/managed-settings.json": json.dumps({STRICT: value})})
rc, out, home = bedrock(files={"managed/managed-settings.json": json.dumps({STRICT: ["skills", "agents", "mcp"]})})
check("with Bedrock a lock that leaves hooks alone passes", rc == 0, (rc, out))
rc, out, home = run(files={"managed/managed-settings.json": json.dumps({STRICT: True})})
check("without Bedrock hooks may be locked to plugins", rc == 0, (rc, out))
for var in ("CLAUDE_CODE_SIMPLE", "CLAUDE_CODE_SAFE_MODE", "CLAUDE_CODE_RESTRICTED"):
    bedrock_refused(f"{var} is set", f"{var} is set here, which turns the daily stop off", extra={var: "1"})
    for rel in (".claude.json", ".claude/.config.json", ".claude/settings.json", ".claude/remote-settings.json", "cos/front/.claude/settings.json",
                "cos/back/.claude/settings.local.json", "managed/managed-settings.json", "managed/managed-settings.d/10-x.json"):
        bedrock_refused(f"{rel} sets {var}", f"sets {var}, which turns the daily stop off", files={rel: json.dumps({"env": {var: "1"}})})
    rc, out, home = run(extra={var: "1"}, files={".claude/settings.json": json.dumps({"env": {var: "1"}})})
    check(f"without Bedrock {var} passes", rc == 0, (rc, out))
bedrock_refused("a stored API key", "stored API key", files={".claude.json": json.dumps({"primaryApiKey": "made-up"})})
bedrock_refused("a profile without a region", "go together", rc_want=2, args=BEDROCK[:2])
bedrock_refused("an administrator's profile", "administrator", rc_want=2, args=("--bedrock-profile", "MyAdmin", "--bedrock-region", "us-east-1"))
bedrock_refused("a region that is none", "an AWS region", rc_want=2, args=("--bedrock-profile", "member", "--bedrock-region", "x; y"))
refused("Bedrock without the option, with its profile there", "CLAUDE_CODE_USE_BEDROCK is set here", extra={"CLAUDE_CODE_USE_BEDROCK": "1"}, files={".aws/credentials": CREDS})

print(f"\n{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
