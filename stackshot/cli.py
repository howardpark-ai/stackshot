#!/usr/bin/env python3
"""stackshot — set up, check and connect a stackshot instance, and the front door to the programs of the package. Stdlib only, Python 3.12+.

  stackshot setup            write the instance config, the data repository, the secrets and this box's client token,
                             install the systemd units, and print the two URIs the Google client and claude.ai need
  stackshot doctor           check the instance and start the server once its OAuth client is filled in; on another
                             machine (no oauth.env, no stackshot.service), check only its client
  stackshot autonomy PERSON KIND   print the person's level for a kind of action (auto, when-told, ask-first, hand-on); exit 0, 10, 11, 12
  stackshot client install   store a machine token, start the puller and add the four Claude Code hooks
  stackshot client mint NAME mint a token for another machine (on the server box); prints the token file's path
  stackshot render-cookie issue|list|revoke ID  (server box) a 30-day read-only cookie for a headless renderer: written to ~/.config/stackshot/render-cookie, never printed (docs/render-cookie.md)
  stackshot sample-board [--port N]        the item, brief and list pages of an invented board on 127.0.0.1, read-only, no sign-in (docs/render-cookie.md, A sample board)
  stackshot board check NAME|CONFIG [--live]  one FAIL line per piece a board still lacks or has as the template's (locale, names, audit, router, units, token, front-door route ...); exit 1 on any (docs/front-door.md, Checking a board)
  stackshot board-personal [--yes]         print (or with --yes make) a personal board for each member who signed in and has none (docs/front-door.md, Creating a board)
  stackshot personal-boards                the fixed job: make and finish each due personal board (off unless [board_create] personal_job = true)
  stackshot brains list|seed               the registry's brain records, one for each board's brain (docs/front-door.md, The registry database)
  stackshot board-create NAME ADDRESS...  print the plan for one more board with its brain (database, process, token; or --brain-url to use one that already runs) and, per address, a new member or an existing one; with --yes make it (docs/front-door.md, Creating a board)

  stackshot <program> ...    run one of the package's programs with the arguments it takes: `stackshot pages clear <key>`,
                             `stackshot config get server.port`, `stackshot client get brief`, `stackshot push <session> <text>`,
                             `stackshot server`, `stackshot puller --once`, `stackshot audit run` ... (PROGRAMS below lists them; `stackshot client`
                             with anything but install or mint is the client program)

How to run it: `uv run stackshot ...` in the checkout (the package is installed by `uv sync`); on a box with no uv, `bin/stackshot ...` from anywhere, or
`python3 -m stackshot ...` from the checkout's root (`python3 stackshot ...` does not run: a folder started that way puts itself, not the checkout, on the import path).
Callers use the program names or the package paths; the checkout's root holds no program of its own.
Each takes -h. INSTALL.md is the walk-through.
"""
from __future__ import annotations

import sys

if sys.version_info < (3, 11):
    sys.exit("stackshot needs Python 3.11 or later (tomllib); this is " + sys.version.split()[0])

import argparse
import datetime
import difflib
import getpass
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time
import tomllib
import traceback
import urllib.request
from pathlib import Path

if __package__ in (None, ""):     # started by its path (python3 stackshot/cli.py): the checkout must be importable
    sys.path[:] = [str(Path(__file__).resolve().parent.parent)] + [p for p in sys.path if os.path.abspath(p or ".") != str(Path(__file__).resolve().parent)]
from stackshot import paths as _paths  # noqa: E402

HERE = _paths.ROOT
EXAMPLE = HERE / "stackshot.example.toml"
HOOKS_DIR = HERE / "client" / "hooks"
CALLBACK_PATH = "/auth/callback"                                  # FastMCP's GoogleProvider default redirect path (stackshot/web/auth/oauth.py _auth)
METADATA_PATH = "/.well-known/oauth-authorization-server"         # the OAuth metadata FastMCP serves at the base URL
CONNECTOR_TOOLS = "mcp__.*"       # every MCP tool: pages.py tells a board write from the rest, on the direct connector or inside a portal script (connectors.py)
OAUTH_KEYS = ("STACKSHOT_GOOGLE_CLIENT_ID", "STACKSHOT_GOOGLE_CLIENT_SECRET")


# ---------------------------------------------------------------------------- small helpers
def say(msg: str = "") -> None:
    print(msg, flush=True)


def default_config() -> Path:
    env = os.environ.get("STACKSHOT_CONFIG")
    return Path(os.path.expanduser(env)) if env else Path.home() / ".config" / "stackshot" / "stackshot.toml"


def write_private(path: Path, text: str) -> None:
    """Write a 0600 file atomically; its directory is made 0700 when it does not exist."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def toml_str(v: str) -> str:
    return json.dumps(v, ensure_ascii=False)


def home_rel(p: Path) -> str:
    """A path as the config writes it: ~/… under the HOME (as the example does), absolute elsewhere."""
    h = Path.home().resolve()
    return "~/" + p.relative_to(h).as_posix() if p == h or h in p.parents else str(p)


def toml_list(vs: list[str]) -> str:
    return "[" + ", ".join(toml_str(v) for v in vs) + "]"


_STR = r'"(?:[^"\\]|\\.)*"|\'[^\']*\''
_VALUE = rf'{_STR}|\[(?:{_STR}|[^\]"\'])*\]|\{{(?:{_STR}|[^}}"\'])*\}}|[^#\s]+'


def patch(text: str, section: str, key: str, value: str) -> str:
    """Replace `key = …` inside `[section]` (up to the next header), keeping the line's trailing comment. Exactly one line
    must match: the example and this code have to agree."""
    lines = text.split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.split("#", 1)[0].strip() == f"[{section}]"), None)
    assert start is not None, f"[{section}] not in the example"
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    rx = re.compile(rf"^({re.escape(key)}\s*=\s*)({_VALUE})(.*)$")
    n = 0
    for i in range(start + 1, end):
        m = rx.match(lines[i])
        if m:
            lines[i] = m.group(1) + value + m.group(3)
            n += 1
    assert n == 1, f"[{section}] {key}: {n} matches in the example"
    return "\n".join(lines)


def comment_out(text: str, section: str, key: str) -> str:
    """`key = …` inside `[section]` turned into a comment, so the file leaves the key unset. Exactly one line must match, as in patch."""
    lines = text.split("\n")
    start = next(i for i, ln in enumerate(lines) if ln.split("#", 1)[0].strip() == f"[{section}]")
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^\s*\[", lines[i])), len(lines))
    hit = [i for i in range(start + 1, end) if re.match(rf"^{re.escape(key)}\s*=", lines[i])]
    assert len(hit) == 1, f"[{section}] {key}: {len(hit)} matches in the example"
    lines[hit[0]] = "# " + lines[hit[0]]
    return "\n".join(lines)


def write_members(text: str, name: str | None, emails: list[str]) -> str:
    """The example, with its one `[[members]]` block written as the given person: `name` and `emails`, the other keys left as the example's own comments. With no name (a board that names
    nobody) the block is left as comments, so the config has no member."""
    lines = text.split("\n")
    i = next(k for k, ln in enumerate(lines) if ln.startswith("[[members]]"))
    j = i + 1
    while j < len(lines) and lines[j].strip() and not lines[j].startswith("["):
        j += 1
    rest = [ln for ln in lines[i + 1:j] if re.match(r"^# (aliases|github|slack_command|agents)\b", ln)]
    if name is None:
        live = ["# [[members]]                           # one table per person who uses the board (docs/configuration.md, \"Members\"); this board names nobody. Restart-only", *rest]
    else:
        live = ["[[members]]                             # one table per person who uses the board (docs/configuration.md, \"Members\"). Restart-only",
                f"name = {toml_str(name)}                        # the name the board and its tools speak of; the first member is the board's person",
                f"emails = {toml_list(emails)}                    # the Google addresses that sign in as this person: at least one, or nobody can sign in", *rest]
    return "\n".join(lines[:i] + live + lines[j:])


def run(cmd: list[str], env: dict | None = None, check: bool = False, quiet: bool = False, cwd: str | None = None) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd)
    if check and r.returncode != 0:
        sys.exit(f"failed ({r.returncode}): {' '.join(shlex.quote(c) for c in cmd)}\n{(r.stdout + r.stderr).strip()[-1500:]}")
    if not quiet and (r.stdout or r.stderr):
        for ln in (r.stdout + r.stderr).rstrip().split("\n"):
            say("    " + ln)
    return r


RUNTIME_BASE = os.environ.get("STACKSHOT_RUNTIME_BASE") or "/run/user"      # where logind makes each user's runtime dir (tests point it elsewhere)
USER_MANAGER_UNREACHABLE = ("`systemctl --user` cannot reach your user manager: export XDG_RUNTIME_DIR=/run/user/$(id -u), "
                            "or log in (ssh, console, su -, sudo -i)")


def repair_xdg() -> None:
    """`systemctl --user` finds the user manager through XDG_RUNTIME_DIR, which only a login sets (pam_systemd): `sudo -u`,
    `lxc exec --user` and cron leave it unset. When it is unset and the user's runtime directory exists (the user manager
    runs: lingering, or a session elsewhere), point it there, as units/scope.sh does for install.sh and deploy.sh."""
    if os.name == "nt" or os.environ.get("XDG_RUNTIME_DIR"):
        return
    d = os.path.join(RUNTIME_BASE, str(os.getuid()))
    if os.path.isdir(d):
        os.environ["XDG_RUNTIME_DIR"] = d


def systemd_ok(no_systemd: bool) -> tuple[bool, str]:
    """Can this box run the unit step? → (yes, why not). The units are user units, so only the user manager is needed
    (never sudo: the system scope was removed in an earlier change)."""
    if no_systemd:
        return False, "--no-systemd"
    if not shutil.which("systemctl"):
        return False, "no systemctl on this box"
    if subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True).returncode != 0:
        return False, USER_MANAGER_UNREACHABLE
    return True, ""


def linger(user: str) -> str:
    """Is lingering on for this user (the user manager runs without a login session and starts at boot)? → yes | no | unknown."""
    if shutil.which("loginctl"):
        r = subprocess.run(["loginctl", "show-user", user, "-p", "Linger", "--value"], capture_output=True, text=True)
        v = r.stdout.strip()
        if r.returncode == 0 and v in ("yes", "no"):
            return v
    flags = Path("/var/lib/systemd/linger")         # loginctl knows no user that is neither logged in nor lingering: logind's own flag files
    if flags.is_dir():
        return "yes" if (flags / user).exists() else "no"
    return "unknown"


USER_UNITS = ("stackshot.service", "stackshot-reload.path", "stackshot-reload.service", "stackshot-portal-sync.service",
              "stackshot-puller.service", "anchor-hub.service", "stackshot-minute.service")


def user_units_installed() -> list[str]:
    """The stackshot units installed for the user manager (~/.config/systemd/user), which is where every unit goes. Any of them
    needs lingering to run without a login session."""
    d = Path.home() / ".config" / "systemd" / "user"
    return [n for n in USER_UNITS if (d / n).is_file()]


LINGER_CMD = "sudo loginctl enable-linger {user}"


def env_with(cfg: Path) -> dict:
    return {**os.environ, "STACKSHOT_CONFIG": str(cfg)}


def load_config(cfg: Path) -> dict:
    with open(cfg, "rb") as f:
        return tomllib.load(f)


def cfg_path(c: dict, *keys: str, default: str = "") -> Path:
    d = c
    for k in keys:
        d = d.get(k, {}) if isinstance(d, dict) else {}
    return Path(os.path.expanduser(str(d or default)))


def oauth_values(p: Path) -> dict[str, bool]:
    """Which OAuth keys carry a value (never the values themselves)."""
    got = {k: False for k in OAUTH_KEYS}
    try:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                k = k.strip()
                if k in got or k.replace("BOARD_MCP_", "STACKSHOT_") in got:
                    got[k.replace("BOARD_MCP_", "STACKSHOT_")] |= bool(v.strip().strip('"').strip("'"))
    except OSError:
        pass
    return got


def local_tz() -> str:
    try:
        v = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if v:
            return v
    except OSError:
        pass
    try:
        v = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"], capture_output=True, text=True, timeout=5).stdout.strip()
        if v:
            return v
    except Exception:
        pass
    return "UTC"


PROC_NET = os.environ.get("STACKSHOT_PROC_NET") or "/proc/net"        # (tests point it elsewhere)


def port_owner(port: int) -> int | None:
    """The uid that holds a listening TCP socket on this port (from /proc/net/tcp and tcp6), or None: nothing listens, or this
    is not Linux. Several people on one box each run their own server on a port of their own; this tells theirs from ours."""
    for name in ("tcp", "tcp6"):
        try:
            rows = Path(PROC_NET, name).read_text(encoding="ascii").splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            f = row.split()
            try:
                if len(f) > 7 and f[3] == "0A" and int(f[1].rsplit(":", 1)[1], 16) == port:
                    return int(f[7])
            except ValueError:
                continue
    return None


def someone_else(port: int) -> str:
    """The name of the other user whose process listens on this port, or "" (free, or ours)."""
    uid = port_owner(port)
    if uid is None or uid == os.getuid():
        return ""
    try:
        import pwd
        return pwd.getpwuid(uid).pw_name
    except (ImportError, KeyError):
        return f"uid {uid}"


def example_port() -> int:
    try:
        return int(load_config(EXAMPLE)["server"]["port"])
    except Exception:
        return 8020


# ---------------------------------------------------------------------------- setup
RULES_MD = """# {title}

The board is {owner}'s coordination board. Every Claude session reads and writes it through the connector; this file is
what the connector's `rules` tool serves.

## Items
- An item is human-level: a deliverable a session owns, a decision {owner} must make, a blocker on someone outside, or a handoff between sessions.
- Working steps (read, edit, run, check) never go on the board; a session tracks those itself.
- The subject says what is to be done, not the area it is in. It carries no tag: the item's group comes from its project.
- Description: what the item is, where it lives, what done means; short `- ` bullets, one fact each (at most {max_lines} lines of {line_max} characters, links by their text), live state only.

## Fields
- `sender`: your own session, required on every create; the server records it as the item's creator.
- `mover`: the session (or {owner}) that moves the item now; `then`: who takes it after.
- `project`: the item's page key, `projects/<slug>` (a page under {pages}).
- `needs`: `decision` (the next move is {owner}'s) or `external` (blocked on someone outside); empty means its mover can act.
- `due`: `YYYY-MM-DD` in {tz}, set only from a real deadline ({owner}'s word, an outside date, or a date a dependency fixes), otherwise left empty: a made-up date reads to {owner} as their own deadline (to expect something back by a date, use a wake).
- `priority`: `p1` to `p3`.
- `next`: the next concrete action, one per line.

## Pages
- Every item belongs to a project page: `{pages}/<key>.md`, markdown with a `## Current state` and a `## Timeline`.
- A board write that changes state (a create, a complete, or an update of description, next, needs, status or due) is followed in the same turn by an edit of that page.
- The edit rewrites its Current state where it changed and adds a dated line under its Timeline (`- **YYYY-MM-DD** | <session> — <what happened>`).
- Then the session commits and pushes the page; the hooks nag at the next prompt while the page is older than the board write.
- Read the page before acting on or advising about an item.

## Writing
- One thing per line, in the description and in `next` alike.
- Mark items completed; never delete them.
"""

PAGE_MD = """---
title: Getting started
type: project
status: active
display-name: {owner_slug}-getting-started
---

# Getting started

## Current state
- This is the first project page, made by `stackshot setup` so the first board item has a page to belong to.
- Items for it use `project = "projects/getting-started"`.
- Rename it, or add pages beside it under `projects/`, as real projects come along.

<!-- timeline -->

## Timeline
- **{date}** | stackshot setup — page created.
"""


def ask(prompt: str, default: str, interactive: bool) -> str:
    if not interactive:
        return default
    try:
        v = input(f"{prompt} [{default}]: ").strip()
    except EOFError:
        v = ""
    return v or default


def is_repo_root(d: Path) -> bool:
    r = subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return r.returncode == 0 and Path(r.stdout.strip()).resolve() == d.resolve()


def inside_repo(d: Path) -> Path | None:
    r = subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return Path(r.stdout.strip()).resolve() if r.returncode == 0 else None


def ensure_identity(repo: Path, owner_user: str) -> None:
    have = all(subprocess.run(["git", "-C", str(repo), "config", k], capture_output=True, text=True).stdout.strip() for k in ("user.name", "user.email"))
    if not have:
        email = f"{owner_user}@{socket.gethostname()}"
        run(["git", "-C", str(repo), "config", "user.name", owner_user], check=True, quiet=True)
        run(["git", "-C", str(repo), "config", "user.email", email], check=True, quiet=True)
        say(f"  git has no identity here: set user.name={owner_user} and user.email={email} in {repo} only")


def cmd_setup(a: argparse.Namespace) -> int:
    cfg = default_config()
    if cfg.exists() and not a.force:
        say(f"{cfg} exists; setup leaves it alone. Rerun with --force to rewrite it, or run bin/stackshot doctor.")
        return 2
    if not a.yes and not sys.stdin.isatty():
        print("stdin is not a terminal, so setup cannot ask: pass the answers as flags and add --yes", file=sys.stderr)
        return 2
    interactive = not a.yes
    user = os.environ.get("USER") or getpass.getuser()
    port = a.port or example_port()
    if not 0 < port < 65536:
        say(f"not a TCP port: {port}")
        return 2
    if other := someone_else(port):
        say(f"port {port} is taken on this box by {other}: each person runs their own server on a port of their own; pass --port <a free port>")
        return 2
    owner = a.owner or ask("Your name, as the board should say it", user, interactive)
    tzname = a.tz or ask("Your timezone", local_tz(), interactive)
    try:
        import zoneinfo
        zoneinfo.ZoneInfo(tzname)
    except Exception:
        say(f"not a timezone this Python knows: {tzname!r}")
        return 2
    base = (a.base_url or ask("Public base URL", f"http://127.0.0.1:{port}", interactive)).rstrip("/")
    emails_s = a.emails if a.emails is not None else ask("Google emails allowed to sign in (comma-separated)", "", interactive)
    emails = [e.strip() for e in emails_s.split(",") if e.strip()]
    prefixes_s = a.prefixes if a.prefixes is not None else ask("Tags an older title may still open with (comma-separated, none needed)", "", interactive)
    prefixes = [p.strip() + " " for p in prefixes_s.split(",") if p.strip()]
    data = Path(os.path.expanduser(a.data or ask("Data repository", "~/stackshot-data", interactive))).resolve()
    pages = Path(os.path.expanduser(a.pages or ask("Project pages directory", str(data / "pages"), interactive))).resolve()

    # 1. the config: the example, patched line by line
    say(f"1. config → {cfg}")
    t = EXAMPLE.read_text(encoding="utf-8")
    title = f"stackshot: {owner}"
    for sec, key, val in (
        ("instance", "title", toml_str(title)),
        ("instance", "timezone", toml_str(tzname)),
        ("instance", "board_url", toml_str(base)),
        ("paths", "repo", toml_str(home_rel(data))),
        ("paths", "store", toml_str(home_rel(data / "board-data"))),
        ("paths", "markdown", toml_str(home_rel(data / "board.md"))),
        ("paths", "rules", toml_str(home_rel(data / "RULES.md"))),
        ("paths", "brain", toml_str(home_rel(pages))),
        ("paths", "fleet_names", toml_str(home_rel(data / "session-names.tsv"))),
        ("subject", "prefixes", toml_list(prefixes)),
        ("auth", "base_url", toml_str(base)),
        ("client", "url", toml_str(base)),
        ("gbrain", "mirror_url", toml_str("")),
        ("server", "port", str(port)),
    ):
        t = patch(t, sec, key, val)
    t = write_members(t, owner, emails)                      # the person and the addresses that sign in as them: one [[members]] table, never the old single-person keys
    t = re.sub(r"\A(# stackshot\.example\.toml)", f"# stackshot.toml — written by `stackshot setup` on {datetime.date.today().isoformat()} from stackshot.example.toml.\n\\1", t, count=1)
    tomllib.loads(t)                                         # never write a file the code cannot read
    cfg.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    cfg.write_text(t, encoding="utf-8")
    c = load_config(cfg)
    secrets = cfg_path(c, "paths", "secrets")
    env = env_with(cfg)

    # 2. the data repository and the pages
    say(f"2. data repository → {data}")
    data.mkdir(parents=True, exist_ok=True)
    if not is_repo_root(data):
        run(["git", "init", "-q", "-b", "main", str(data)], check=True, quiet=True)
        say("  git init (branch main)")
    ensure_identity(data, user)
    (data / "board-data").mkdir(exist_ok=True)
    (data / "RULES.md").write_text(RULES_MD.format(title=str(c.get("instance", {}).get("title") or title), owner=owner, tz=tzname, pages=str(pages),
                                                   max_lines=int(c.get("description", {}).get("max_lines", 8)), line_max=int(c.get("description", {}).get("line_max", 120))), encoding="utf-8")
    slug = re.sub(r"[^a-z0-9]+", "-", user.lower()).strip("-") or "owner"
    page = pages / "projects" / "getting-started.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    if not page.exists():
        page.write_text(PAGE_MD.format(owner_slug=slug, date=datetime.datetime.now(__import__("zoneinfo").ZoneInfo(tzname)).date().isoformat()), encoding="utf-8")
        say(f"  first page → {page}")
    host = socket.gethostname()
    letter = str(c.get("fleet", {}).get("publisher_letter") or "a")
    (data / "session-names.tsv").write_text("# os hostname\tfleet name\tletter (stackshot setup)\n" + f"{host}\t{host}\t{letter}\n", encoding="utf-8")
    if data not in pages.parents and pages != data and inside_repo(pages) is None:
        # pages outside the data repository and in no repository: they get one of their own (the page rule commits pages)
        run(["git", "init", "-q", "-b", "main", str(pages)], check=True, quiet=True)
        ensure_identity(pages, user)
        run(["git", "-C", str(pages), "add", "-A"], check=True, quiet=True)
        run(["git", "-C", str(pages), "commit", "-q", "-m", "stackshot setup"], check=True, quiet=True)
        say(f"  pages are outside the data repository: git init {pages} and committed the first page there")
    run([sys.executable, _paths.program("projects", "pages"), "registry"], env=env, check=True)     # projects.json, so the first item has a page
    run(["git", "-C", str(data), "add", "-A"], check=True, quiet=True)
    if subprocess.run(["git", "-C", str(data), "diff", "--cached", "--quiet"]).returncode != 0:
        run(["git", "-C", str(data), "commit", "-q", "-m", "stackshot setup"], check=True, quiet=True)
        say("  committed: stackshot setup")
    if not subprocess.run(["git", "-C", str(data), "remote"], capture_output=True, text=True).stdout.strip():
        say("  no origin remote yet: add one (git -C %s remote add origin <url>) or set [publish] git = false" % shlex.quote(str(data)))

    # 3. the secrets
    say(f"3. secrets → {secrets}")
    secrets.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(secrets, 0o700)
    oauth = secrets / "oauth.env"
    if oauth.exists() and oauth.read_text(encoding="utf-8").strip():
        say("  oauth.env exists: left as it is")
    else:
        write_private(oauth, "# The Google OAuth client (Web application) for the connector and the board; fill both, then bin/stackshot doctor\n"
                             + "".join(f"{k}=\n" for k in OAUTH_KEYS))
        say("  oauth.env written (0600, both values empty)")
    say("  ui-session.key: the server makes it (0600) on its first start")

    # 4. this box's client token
    say(f"4. client token for this box ({host})")
    try:
        clients = json.loads((secrets / "clients.json").read_text(encoding="utf-8"))
    except Exception:
        clients = {}
    if (secrets / "client.token").exists() and host in clients:
        # the token stays; client.url follows [server] port, which a rerun with --force --port may have changed
        srv = c.get("server", {})
        write_private(secrets / "client.url", f"http://{srv.get('host') or '127.0.0.1'}:{srv.get('port') or port}\n")
        say("  already minted: kept; client.url → the local port")
    else:
        r = run([sys.executable, _paths.program("fleet", "client"), "mint", host], env=env, quiet=True)
        if r.returncode != 0:
            say((r.stdout + r.stderr).strip()); return 1
        say(f"  {secrets / 'client-tokens' / (host + '.token')} (0600), installed as client.token; client.url → the local port")

    # 5. the units
    ok, why = systemd_ok(a.no_systemd)
    linger_off = False
    if ok:
        say("5. systemd units (user units, systemctl --user)")
        if run([str(HERE / "install.sh"), "units", "--force-host", "--quiet-hint", "--config", str(cfg)]).returncode != 0:
            say("  install.sh units failed; fix the above, then bin/stackshot doctor"); return 1
        r = run([str(HERE / "install.sh"), "puller", "--start", "--config", str(cfg)])
        if r.returncode != 0:
            say("  the puller did not start; bin/stackshot doctor checks it again")
        say("  stackshot.service is installed and enabled, not started: it needs oauth.env (doctor starts it)")
        linger_off = linger(user) != "yes"       # install.sh tried to switch it on; what it could not do is repeated at the end
    else:
        say(f"5. systemd units: skipped ({why}); install them later with ./install.sh units --config {cfg}")

    say()
    say(f"Google OAuth redirect URI:   {base}{CALLBACK_PATH}")
    say(f"claude.ai connector URL:     {base}{c.get('server', {}).get('path') or '/mcp'}")
    say()
    if linger_off:
        say(f"lingering is off for {user}: the services stop at logout and do not start at boot. Run this once as root:  {LINGER_CMD.format(user=user)}")
    say(f"fill oauth.env ({oauth}), then run bin/stackshot doctor")
    return 0


# ---------------------------------------------------------------------------- board-create
SIGNIN_NOTE = ("The new board's pages need a sign-in. Where several boards share one web address, the first board serves the sign-in, not the new one: it signs in a member of any board, "
               "and the new board accepts that sign-in only while the two boards' ui-session.key files are the same (otherwise it rejects the first board's cookie each time). "
               "If the first board has [auth] ui_open = true, it starts no sign-in at all.")


def board_files(plan, req, owner_cfg: dict, members_file: str) -> tuple[str, str]:
    """(the new board's config text, its RULES.md): the example patched for this board, then the tables of a board behind the front door."""
    inst = owner_cfg.get("instance") or {}
    tzname = str(inst.get("timezone") or "UTC")
    from stackshot.core import board_addresses as _addresses
    from stackshot.core import members as _members
    from stackshot.core import board_create as _bc
    from stackshot.core import local_socket
    from stackshot.core import frontdoor_files as _files
    admin = plan.admin or req.members[0]                    # the board's own user: the rulebook speaks of them, and [invites] admins lists them
    try:
        record = _files.read_member_records(members_file).get(admin)      # None for an address no member holds yet
    except _files.FileError:
        record = None                                       # the board is still made: apply's member step says what is wrong with the file
    label = admin
    if "@" in admin:                                        # a key that is an address is never written as a name
        label = _addresses.slug_of(admin)
        if label == _addresses.FALLBACK:                    # its local part makes no name
            label = ""
    name = _members.plain_line((record.display_name if record else "") or label)      # no line break or control character reaches the rulebook
    owner = name or _members.PLACEHOLDER
    base = (req.base_url or f"http://127.0.0.1:{req.port}").rstrip("/")
    sock = local_socket.beside(local_socket.own(owner_cfg), plan.name)
    home, data = plan.home, plan.home / "data"
    pages = home / "pages" if req.no_agent and not req.brain_url else data / "pages"      # a no-agent board's own brain writes there itself (GbrainMinter content_root)
    t = EXAMPLE.read_text(encoding="utf-8")
    for sec, key, val in (
        ("instance", "title", toml_str(f"stackshot: {plan.name}")),
        ("instance", "timezone", toml_str(tzname)),
        ("instance", "board_url", toml_str(base)),
        ("paths", "repo", toml_str(str(data))),
        ("paths", "store", toml_str(str(data / "board-data"))),
        ("paths", "markdown", toml_str(str(data / "board.md"))),
        ("paths", "rules", toml_str(str(data / "RULES.md"))),
        ("paths", "autonomy", toml_str(str(data / "autonomy.toml"))),
        ("paths", "brain", toml_str(str(pages))),
        ("paths", "fleet_names", toml_str(str(data / "session-names.tsv"))),
        ("paths", "state", toml_str(str(home / "state"))),
        ("paths", "secrets", toml_str(str(home / "secrets"))),
        ("auth", "base_url", toml_str(base)),
        ("auth", "ui_open", "false"),                        # a new board asks for its own sign-in: the example's `true` is for a local demo
        ("client", "url", toml_str(base)),
        ("gbrain", "mirror_url", toml_str("")),
        ("server", "port", str(req.port)),
        ("board", "kind", toml_str(req.kind)),
        ("board", "agents", "false" if req.no_agent else "true"),
        ("github", "issues_letter", toml_str("s")),          # no GitHub mirror: the board writes its items <board name>#N (stored s/<n>.json), not s<n>
    ):
        t = patch(t, sec, key, val)
    if sock:
        t = patch(t, "server", "socket", toml_str(sock))
    from stackshot.core.config import INSTANCE_DEFAULTS, INSTANCE_KEYS, INSTANCE_TABLES
    example = tomllib.loads(t)
    for sec, key in [(sec, key) for sec in INSTANCE_TABLES for key in example.get(sec, {})] + list(INSTANCE_KEYS):
        if key in example.get(sec, {}):                      # a setting of the server: left unset in the board's file, which would not be read (core/config.py)
            t = comment_out(t, sec, key)
    for *tables, key in INSTANCE_DEFAULTS:                   # a board takes the instance config's unless its file sets the key: the example's value would count as set
        table = example
        for name in tables:
            table = table.get(name, {})
        if key in table:
            t = comment_out(t, ".".join(tables), key)
    t = write_members(t, None, [])                           # the board's people are the members the front door's file lists for it: the example's member names nobody
    t = re.sub(r"(?m)^\[\[machines_panel\.packages\]\].*\n(?:(?!\[).+\n)*", "", t)      # a package row reads this server's own programs: no new member's page shows them
    door = owner_cfg.get("frontdoor") or {}
    # a board the job makes is asked by the sign-in service at once (personal_job.add_verify_url), so it reads that service's own secret; else its own, which the owner lines up by hand
    signin = owner_cfg.get("frontdoor_signin") or {}
    verify = (str(signin.get("verify_secret_file") or "") if req.by_job else "") or str(plan.home / 'secrets' / _bc.VERIFY_KEY)
    behind = [f"members_file = {toml_str(members_file)}", f"board_name = {toml_str(plan.name)}",
              f"verify_secret_file = {toml_str(verify)}"]
    if door.get("identity_secret_file"):
        behind.insert(0, f"identity_secret_file = {toml_str(str(door['identity_secret_file']))}")
    from stackshot.core import frontdoor_config as _fc
    brains = sorted({b.name for b in _fc.parse(owner_cfg)[0].brains()} | {_bc.brain_backend_name(plan.name)})      # this board has no backend list: it learns which names in the members file are brains from here
    behind.append(f"brains = {toml_list(brains)}                    # the front door's brain backends: never a board of the menu, the list or the all-boards view")
    t += ("\n# --- written by `stackshot board-create` ---\n[behind_frontdoor]\n" + "\n".join(behind) + "\n"
          f"\n[web]\npath_prefix = {toml_str(plan.name)}                   # the board's pages answer under /{plan.name}/; without it a signed-in member gets 404 there\n"
          f"\n[invites]\nadmins = {toml_list([admin])}\n"
          + ("" if req.brain_url else
             "\n[brain_db]                                        # this board's brain database (the server's own settings are [board_create.brain_server] in the front door's config)\n"
             f"url = {toml_str(plan.address)}\npassword_file = {toml_str(str(plan.home / 'secrets' / 'brain-db.password'))}\n"
             f"serve_port = {req.brain}                            # the port of this board's own gbrain (stackshot-brain-{plan.name}.service)\n"
             + (f"spend_cap_usd_per_day = {req.spend_cap:g}\n" if req.spend_cap else
                "# spend_cap_usd_per_day =                          # unset = the brain's model steps are refused; set it (10 = ten dollars a day, KST day) to turn the cap on\n")))
    tomllib.loads(t)                                         # never write a file the code cannot read
    rules = RULES_MD.format(title=f"stackshot: {plan.name}", owner=owner, tz=tzname, pages=str(pages), prefixes="`[todo] `", max_lines=8, line_max=120)
    return t, rules


def _record_brain(plan, req, s, backup: str = "") -> None:
    """The brain record of a board just made (core/brain_records.py). Said and never raised: the board is made, and `stackshot brains seed --apply` writes a record this run could not."""
    from stackshot.core import board_create as bc
    from stackshot.core import brain_records as br
    from stackshot.registry import connect
    if not connect.configured():
        return
    fields = {"mode": "attached", "url": plan.brain_url, "maintenance": False} if req.brain_url else br.of_board(plan.name, bc.paths_of(plan.home, plan.name)["config"], s.backends)
    try:
        for name, got in br.write([(plan.name, req.kind, {**(fields or {}), "backup_destination": backup or None})]):
            say(f"  brain record of {name}: {got}")
    except br.Unavailable as e:
        say(f"  brain record of {plan.name} not written: {e}; then run `stackshot brains seed --apply`")


def cmd_board_create(a: argparse.Namespace) -> int:
    from stackshot.core import board_create as bc
    from stackshot.core import invites
    cfg = default_config()
    if not cfg.exists():
        say(f"no config at {cfg}: this command runs where the front door's config is (run bin/stackshot setup first)")
        return 2
    owner_cfg = load_config(cfg)
    s = bc.settings_of(owner_cfg)
    members: list[str] = []
    for raw in a.members:
        addr = invites.address_of(raw)
        if not addr:
            say(f"not an address: {raw!r}")
            return 2
        if addr not in members:
            members.append(addr)
    try:
        req = bc.Request(bc.check_name(a.name), tuple(members), a.port, a.base_url or "", a.brain_port or 0, bc.check_kind(a.kind, tuple(members)), a.brain_url or "", no_agent=a.no_agent)
        server = bc.PsqlServer(s.server) if s.server.usable() else None
        minter = bc.GbrainMinter(s.gbrain_program) if shutil.which(s.gbrain_program) else None
        plan = bc.make_plan(s, req, server, minter=minter)
        say(bc.render_plan(plan))
        if not a.yes:
            if not plan.server_reached:
                why = ("no database server is set: put host, port and admin_user in [board_create.brain_server] of the config"
                       if not s.server.usable() else "the database server was not reached (see the brain database line)")
                say(f"\ndry run: nothing was written. --yes would make nothing yet: {why}.")
            else:
                say("\ndry run: nothing was written. Run again with --yes to make what is marked new.")
            return 0
        if plan.done:
            say("\nnothing to do: the board is as the plan says.")
            return 0
        bc.apply(plan, s, req, server, lambda p: board_files(p, req, owner_cfg, s.members_file), HERE, say, minter)
        _record_brain(plan, req, s)
    except bc.CreateError as e:
        say(f"board-create: {e}")
        return 1 if a.yes else 2
    units = ""
    if req.no_agent:
        units = (" Run `./install.sh units` in the checkout: it installs the board's minute unit, without which a parked item never wakes."
                 + (f" Put a git copy of that brain's pages at {plan.home / 'data' / 'pages'} (the board's [paths] brain), kept current: an item is refused until its project page is there." if req.brain_url else ""))
    if req.brain_url:
        say(f"\nthe board {req.name!r} is made, attached to the existing brain at {plan.brain_url}. Nothing is started and nothing was sent. Next, by hand: put a token of that brain "
            f"(read and write scope, minted with gbrain's token command on the brain's host) in {plan.home / 'secrets' / 'brain.token'} (0600), add the front door entry above to the front door's config, "
            f"install and start {plan.home / ('stackshot-board-' + req.name + '.service')}, and tell each member (the invite mail is the admin's own step).{units}")
        say(SIGNIN_NOTE)
        return 0
    say(f"\nthe board {req.name!r} is made. Nothing is started and nothing was sent. Next, by hand: add the front door entry above to the front door's config, "
        f"install and start {plan.home / ('stackshot-board-' + req.name + '.service')} and {plan.home / ('stackshot-brain-' + req.name + '.service')}, "
        f"and tell each member (the invite mail is the admin's own step).{units}")
    say(SIGNIN_NOTE)
    return 0


def _personal_names(s, chosen: list[str]):
    """The board_addresses.Roster a personal board's name is chosen against: the boards and backends the front door and the members file name, the folders of boards_dir, and `chosen`."""
    from stackshot.core import board_addresses as ba
    from stackshot.core import board_create as bc
    from stackshot.core import frontdoor_files as files
    boards, other, declared = ba.world(s.backends, s.members_file)
    boards = list(boards)
    try:
        boards += [d.name for d in Path(os.path.expanduser(s.boards_dir)).iterdir() if d.is_dir() and d.name not in boards and d.name not in other]
    except OSError:
        pass
    try:
        file = ba.read_strict(s.members_file)
    except (ba.AddressError, files.FileError):
        file = {}
    return ba.Roster(tuple(boards) + tuple(chosen), other | {bc.brain_backend_name(n) for n in chosen}, declared, file)


def _record_personal(s, pairs, due: list[tuple[str, str]], yes: bool) -> int:
    """`board-personal --record`: for each due member, the board's name as `board-personal` would choose it, recorded in the registry and hosted nowhere (core/invites.py `record`). Prints no sign-in address."""
    from stackshot.core import board_addresses as ba
    from stackshot.core import board_create as bc
    from stackshot.core import frontdoor_files as files
    from stackshot.core import invites
    chosen: list[str] = []
    for member, _address in due:
        shown = "(an address)" if "@" in member else member
        try:
            name = bc.check_name(ba.default_for(member, _personal_names(s, chosen)))
            chosen.append(name)
            if yes:
                invites.record(member, name, s.members_file)
        except (ba.AddressError, bc.CreateError, files.FileError, invites.InviteError) as e:
            say(f"board-personal: {shown}: {e}")
            return 1
        say(f"member {shown}: personal board {name} " + ("recorded, not hosted" if yes else "would be recorded, not hosted"))
    if not yes:
        say("dry run: nothing was written. Run again with --yes to record.")
    return 0


def cmd_board_personal(a: argparse.Namespace) -> int:
    """`stackshot board-personal [--yes] [--brain-url URL]`: a personal board for each member of the members file who is due one and holds none (core/personal_boards.py), made by board-create's own plan and apply."""
    from stackshot.core import board_addresses as ba
    from stackshot.core import board_create as bc
    from stackshot.core import frontdoor_files as files
    from stackshot.core import invites
    from stackshot.core import personal_boards as pb
    from stackshot.web.i18n import t
    cfg = default_config()
    if not cfg.exists():
        say(f"no config at {cfg}: this command runs where the front door's config is (run bin/stackshot setup first)")
        return 2
    owner_cfg = load_config(cfg)
    s = bc.settings_of(owner_cfg)
    mine = pb.settings_of(owner_cfg)
    if not mine.port_base and not a.record:
        say(t("personal.refuse.port_base"))
        return 2
    if mine.accounts not in pb.ACCOUNTS:
        say(t("personal.refuse.accounts", value=mine.accounts))
        return 2
    if not s.members_file:
        say(t("personal.refuse.members_file"))
        return 2
    try:
        pairs = files.member_pairs(s.members_file)
        brain_url = bc.check_brain_url(a.brain_url)[0] if a.brain_url else ""
    except (files.FileError, bc.CreateError) as e:
        say(t("personal.refuse.read", why=str(e)))
        return 2
    by_job = getattr(a, "job", False)
    unfinished: dict[str, str] = {}
    if by_job:
        from stackshot.core import personal_job as pj
        unfinished = pj.pending(s.boards_dir)
    # a board the job left unfinished does not count as its member's, so the member stays due and that board is made whole
    due = pb.missing(pairs, [k for k in pb.kinds_in(s.boards_dir, owner_cfg) if k[0] not in unfinished.values()], registered=mine.accounts == pb.REGISTERED)
    if not due:
        say(t("personal.none", accounts=mine.accounts))
        return 0
    say(t("personal.head", count=len(due), accounts=mine.accounts))
    if brain_url and len(due) > 1 and not a.record:
        say(t("personal.refuse.read", why=f"--brain-url would give {len(due)} personal boards one brain, so each member could read what the others write: leave it out"))
        return 2
    if a.record:
        return _record_personal(s, pairs, due, a.yes)
    base = Path(os.path.expanduser(s.boards_dir))
    server = bc.PsqlServer(s.server) if s.server.usable() else None
    minter = bc.GbrainMinter(s.gbrain_program) if shutil.which(s.gbrain_program) else None
    chosen: list[str] = []
    used: set[int] = set()
    made = 0
    failed = False
    for member, address in due:
        who = pj.shown(member) if by_job else member
        try:
            held = unfinished.get(invites.address_of(address), "")
            name = held or ba.default_for(member, _personal_names(s, chosen))
            config = base / name / "stackshot.toml"
            if held and config.is_file():
                port = tomllib.loads(config.read_text(encoding="utf-8"))["server"]["port"]
                used.update((port, port + 1))
            else:
                port = pb.next_port(mine.port_base, lambda p: bool(bc._port_holder(base, name, p)), used, not brain_url)
            chosen.append(name)
            req = bc.Request(bc.check_name(name), (invites.address_of(address),), port, "", 0, bc.check_kind("personal", (address,)), brain_url, mine.cap if by_job else 0, by_job)
            plan = bc.make_plan(s, req, server, minter=minter)
            if by_job:
                say(f"personal-boards: {name}: " + ("resuming" if held else "making") + f" the personal board of {who}, on port {port}")
            else:
                say(t("personal.member", member=member, address=address, name=name, port=port))
                say(bc.render_plan(plan))
                say(t("personal.door_line", member=member, name=name))
            if not a.yes:
                continue
            if plan.done:
                say(t("personal.present", name=name))
                continue
            bc.apply(plan, s, req, server, lambda p, r=req: board_files(p, r, owner_cfg, s.members_file), HERE, say, minter)
            _record_brain(plan, req, s, mine.backup)
            made += 1
            if by_job:
                say(f"personal-boards: {name}: the board is made ({plan.home}). The job starts its units and writes its front door entry next. Nothing is sent to the member.")
                say(t("personal.door_line", member=who, name=name))
            else:
                say(t("personal.made", name=name, member=member, home=str(plan.home)))
        except (bc.CreateError, ValueError, OSError, KeyError) as e:
            say(t("personal.failed", member=who, why=str(e)))
            if not by_job:
                return 1 if a.yes else 2
            failed = True      # one member's board does not hold up the others'

    if not a.yes:
        say(t("personal.dry"))
        return 0
    say(t("personal.summary", count=made))
    return 1 if failed else 0


def cmd_personal_boards(a: argparse.Namespace) -> int:
    """`stackshot personal-boards`: the fixed job (core/personal_job.py). It makes each due personal board as `board-personal --yes` does, then finishes every board it made: units, front door entry,
    splitter, brain record. No arguments; off unless `[board_create] personal_job = true`."""
    from stackshot.core import board_create as bc
    from stackshot.core import personal_boards as pb
    from stackshot.core import personal_job as job
    cfg = default_config()
    if not cfg.exists():
        say(f"no config at {cfg}: this command runs where the front door's config is")
        return 2
    with job.no_addresses():
        try:
            owner_cfg = load_config(cfg)
            s, mine = bc.settings_of(owner_cfg), pb.settings_of(owner_cfg)
            if not mine.job:
                say("personal-boards: off ([board_create] personal_job is not true); nothing is made")
                return 0
            lacks = job.lacks(owner_cfg, s, mine)
            if lacks:
                for line in lacks:
                    say(f"personal-boards: {line}")
                say("personal-boards: nothing is made until a board can be made with no hand step")
                return 2
            made = cmd_board_personal(argparse.Namespace(yes=True, record=False, brain_url="", job=True))
            failed = job.finish_all(cfg, s, mine, HERE, say)
            return made or (1 if failed else 0)
        except Exception:      # noqa: BLE001  (printed here, inside the context that takes the addresses out)
            say(f"personal-boards: failed\n{traceback.format_exc()}")
            return 1


def cmd_brains(a: argparse.Namespace) -> int:
    """`stackshot brains list|seed`: the brain records of the registry (registry/brains.py)."""
    from stackshot.core import board_create as bc
    from stackshot.core import brain_records as br
    from stackshot.core import personal_boards as pb
    from stackshot.core import personal_job as pj
    from stackshot.registry import brains
    cfg = default_config()
    if not cfg.exists():
        say(f"no config at {cfg}: this command runs where the front door's config is")
        return 2
    owner_cfg = load_config(cfg)
    s = bc.settings_of(owner_cfg)
    try:
        if a.bcmd == "list":
            with br.open_registry() as conn:
                records = brains.rows(conn)
            for r in records:      # an ops job's log may hold this: a member whose name is an address is named without it
                r["owners"] = [pj.shown(o) for o in r["owners"]]
            if a.json:
                say(json.dumps(records, indent=1, sort_keys=True))
            else:
                for r in records:
                    say("  ".join(f"{k}={','.join(v) if isinstance(v, list) else '-' if v is None else v}" for k, v in r.items()))
            return 0
        backup: dict[str, str] = {}
        for pair in a.backup:
            board, eq, dest = pair.partition("=")
            if not (eq and board and dest):
                say(f"brains seed: --backup takes BOARD=DESTINATION, not {pair!r}")
                return 2
            backup[board] = dest
        kinds = pb.kinds_in(s.boards_dir, owner_cfg)
        unknown = sorted(set(backup) - {name for name, _kind in kinds})
        if unknown:
            say(f"brains seed: --backup names no board here: {', '.join(unknown)}")
            return 2
        records = []
        for name, kind in kinds:
            home = Path(os.path.expanduser(s.boards_dir)) / name / "stackshot.toml"
            fields = br.of_board(name, home if home.is_file() else cfg, s.backends)
            if fields is None:
                say(f"{name}: no brain ([brain_db] in its config, or a front door brain backend)")
                continue
            records.append((name, kind, {**fields, "backup_destination": backup.get(name)}))
        if not a.apply:
            for name, _kind, fields in records:
                say(f"{name}: would record " + "  ".join(f"{k}={v}" for k, v in fields.items() if v is not None))
            say("dry run: nothing was written and the database was not asked. Run again with --apply to write.")
            return 0
        # a record already there is left whole, but a destination given here is written on it
        out = br.write([r for r in records if r[0] not in backup], keep=True) + br.write([r for r in records if r[0] in backup])
    except br.Unavailable as e:
        say(f"brains: {e}")
        return 1
    for name, got in out:
        say(f"{name}: {got}")
    return 1 if any(got not in ("written", "kept") for _n, got in out) else 0


def cmd_board_check(a: argparse.Namespace) -> int:
    """`stackshot board check NAME|CONFIG [--live]`: one line per piece of a board that is still the template's or missing (tools/board_check.py). Exit 1 when any is; 2 for a board not found."""
    from stackshot.tools import board_check as chk
    from stackshot.core import board_create as bc
    arg = Path(os.path.expanduser(a.board))
    if arg.is_file():
        config = arg
    else:
        main = default_config()
        try:
            boards_dir = bc.settings_of(load_config(main)).boards_dir if main.exists() else bc.DEFAULT_BOARDS_DIR
        except Exception as e:  # noqa: BLE001  (a main config that cannot be read is one line, as a config that cannot be read is in the check)
            say(f"board check: the main config {main} cannot be read ({type(e).__name__}); give the path of the board's stackshot.toml instead of its name")
            return 2
        config = Path(os.path.expanduser(boards_dir)) / a.board / "stackshot.toml"
    if not config.is_file():
        say(f"board check: no config at {config} (give the board's name, or the path of its stackshot.toml)")
        return 2
    name = "" if arg.is_file() else a.board           # a path: the board's name is its [behind_frontdoor] board_name (check reads it)
    main = Path(os.path.expanduser(a.main_config)) if a.main_config else None
    fails, skips = chk.check(config, a.live, Path(os.path.expanduser(a.unit_dir)), name=name, main_config=main)
    for line in fails + skips:
        say(line)
    skips = [s for s in skips if not s.startswith(chk.NOTE)]      # a note is printed above and is no probe left out
    parts = ([f"{len(fails)} piece(s) missing"] if fails else []) + ([f"{len(skips)} probe(s) not run"] if skips else [])
    tail = "" if not skips else (f" ({', '.join(chk.skipped(skips))})" if a.live else " (run with --live on the box where the board runs)")
    say(f"board check {name or config.parent.name}: " + (", ".join(parts) if parts else "complete") + tail)
    return 1 if fails else 0


def _address_world():
    """(the owner's config, the front door settings, the members file, the board ids, the other ids, the declared addresses) or None with a line said."""
    from stackshot.core import board_addresses as ba
    from stackshot.core import frontdoor_config as fc
    cfg = default_config()
    if not cfg.exists():
        say(f"no config at {cfg}: this command runs where the front door's config is (run bin/stackshot setup first)")
        return None
    owner_cfg = load_config(cfg)
    door = fc.parse(owner_cfg)[0]
    mf = door.members_file or ""
    if not mf:
        say("no [frontdoor] members_file in the config: the boards' addresses are kept beside it")
        return None
    boards, other, declared = ba.world(door.backends, mf)
    return mf, boards, other, declared


def cmd_board_rename(a: argparse.Namespace) -> int:
    from stackshot.core import board_addresses as ba
    w = _address_world()
    if w is None:
        return 2
    mf, boards, other, declared = w
    try:
        got = ba.rename(mf, a.board, a.address, boards=boards, other_ids=other, declared=declared)
    except ba.AddressError as e:
        say(f"board-rename: {e}")
        return 1
    say(f"the board {a.board!r} is now named {got!r} ({ba.path_for(mf)}): its web address, its label and the `board` argument of a call all say {got!r} (the id {a.board!r} still works in a call).")
    return 0


def cmd_board_addresses(a: argparse.Namespace) -> int:
    from stackshot.core import board_addresses as ba
    w = _address_world()
    if w is None:
        return 2
    mf, boards, other, declared = w
    try:
        file = ba.read_strict(mf)
        roster = ba.Roster(boards, other, declared, file)
        for b in boards:
            say(f"  {b}  name {roster.address(b)}" + ("" if file.get(b) or declared.get(b) else "  (its id: none set)"))
        props = ba.apply_defaults(mf, boards=boards, other_ids=other, declared=declared) if a.yes else ba.plan_defaults(mf, boards=boards, other_ids=other, declared=declared, file=file)
    except ba.AddressError as e:
        say(f"board-addresses: {e}")
        return 1
    for p in props:
        say(f"  {p.board}  -> {p.address or '(none)'}  {p.why}")
    wrote = [p for p in props if p.address]
    say(("wrote " if a.yes else "dry run: nothing was written; --yes would write ") + f"{len(wrote)} address(es)" + (f" to {ba.path_for(mf)}" if a.yes and wrote else "")
        + (f"; {len(props) - len(wrote)} board(s) need one by hand (board-rename)" if len(props) > len(wrote) else ""))
    return 0 if len(props) == len(wrote) else 1


def cmd_registry_import(a: argparse.Namespace) -> int:
    from stackshot.core import frontdoor_config as fc
    from stackshot.registry import exchange
    cfg = default_config()
    if not cfg.exists():
        say(f"no config at {cfg}: this command runs where the front door's config is (run bin/stackshot setup first)")
        return 2
    owner_cfg = load_config(cfg)
    mf = a.members_file or fc.parse(owner_cfg)[0].members_file or ""
    if not mf:
        say("no [frontdoor] members_file in the config (or --members-file): the registry files are beside it")
        return 2
    if a.replace and not a.write:
        say("registry import: --replace goes with --write")
        return 2
    return exchange.import_(os.path.expanduser(mf), say, write=a.write, replace=a.replace, cfg=owner_cfg)


# ---------------------------------------------------------------------------- doctor
def unit_active(name: str, user: bool) -> str:
    cmd = ["systemctl"] + (["--user"] if user else []) + ["is-active", name]
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip() or "unknown"


def read_only_standby() -> bool:
    """True on a read-only standby: STACKSHOT_READ_ONLY exactly 1, in this process's environment or in the one the user manager gives stackshot.service (Environment= and, over it, the last
    STACKSHOT_READ_ONLY= line of an EnvironmentFile=). The same answer as units/scope.sh standby(), which install.sh and deploy.sh ask: there the minute unit is removed, so the doctor must not miss it."""
    if os.environ.get("STACKSHOT_READ_ONLY") == "1":
        return True

    def show(prop: str) -> str:
        return subprocess.run(["systemctl", "--user", "show", "stackshot.service", "-p", prop, "--value"], capture_output=True, text=True).stdout

    v = "1" if "STACKSHOT_READ_ONLY=1" in show("Environment").split() else ""
    for entry in show("EnvironmentFiles").splitlines():
        path = entry.rsplit(" (ignore_errors=", 1)[0] if " (ignore_errors=" in entry else entry
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError:
            continue
        for ln in text.splitlines():
            m = re.match(r"\s*STACKSHOT_READ_ONLY=(.*)$", ln)
            if m:
                v = m.group(1).strip().strip("\"'").strip()
    return v == "1"


def http_ok(url: str, timeout: int = 10, socket_path: str = "") -> bool:
    if socket_path:
        from stackshot.core import local_socket
        try:
            with local_socket.urlopen(url, timeout, path=socket_path) as r:
                return 200 <= r.status < 300
        except Exception:
            return False
    if shutil.which("curl"):
        return subprocess.run(["curl", "-sf", "-o", os.devnull, "-m", str(timeout), url], capture_output=True).returncode == 0
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 300
    except Exception:
        return False


HOOK_SIGNS = {                     # event → what a stackshot hook command carries there (this checkout's or an older shim's)
    "SessionStart": ("session-start.sh", "keeper"),
    "UserPromptSubmit": ("nag",),
    "PostToolUse": ("touch",),
    "Stop": ("check",),
}


def plugin_hook_entries() -> dict[str, list]:
    """The hook entries of the enabled stackshot Claude Code plugin (`stackshot@<marketplace>` in the user settings'
    enabledPlugins), read from the hooks/hooks.json of each install path listed in plugins/installed_plugins.json.
    Empty when the plugin is not enabled, not installed or its hooks file does not read."""
    claude = Path.home() / ".claude"
    def load(path: Path) -> dict:
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        return d if isinstance(d, dict) else {}
    enabled = load(claude / "settings.json").get("enabledPlugins")
    names = [k for k, v in (enabled if isinstance(enabled, dict) else {}).items() if v is True and str(k).startswith("stackshot@")]
    installed = load(claude / "plugins" / "installed_plugins.json").get("plugins")
    out: dict[str, list] = {}
    for name in names:
        recs = installed.get(name) if isinstance(installed, dict) else None
        for inst in recs if isinstance(recs, list) else []:
            where = inst.get("installPath") if isinstance(inst, dict) else None
            if not where:
                continue
            doc = load(Path(str(where)) / "hooks" / "hooks.json")
            hooks = doc.get("hooks") if isinstance(doc.get("hooks"), dict) else doc      # the file wraps its events in "hooks"
            for ev, entries in hooks.items():
                if isinstance(entries, list):
                    out.setdefault(ev, []).extend(e for e in entries if isinstance(e, dict))
    return out


def hooks_present(settings: dict, extra: dict | None = None) -> list[str]:
    """The events that carry a stackshot page hook, in the settings' hooks or in `extra` (the enabled plugin's, same shape)."""
    have = []
    own = settings.get("hooks") if isinstance(settings, dict) else None
    for ev, signs in HOOK_SIGNS.items():
        entries = []
        for src in (own, extra):
            got = src.get(ev) if isinstance(src, dict) else None
            entries += got if isinstance(got, list) else []
        for entry in entries:
            hs = entry.get("hooks") if isinstance(entry, dict) else None
            cmds = [str(h.get("command") or "") for h in (hs if isinstance(hs, list) else []) if isinstance(h, dict)]
            if any(("project-page" in c or "pages.py" in c or "client/hooks" in c) and any(s in c for s in signs) for c in cmds):
                have.append(ev); break
    return have


def hooks_line(settings: dict, sp: Path) -> tuple[bool, str]:
    """doctor's hooks line: (all four present, text). Hooks the stackshot plugin carries count when it is enabled."""
    own = hooks_present(settings)
    plug = plugin_hook_entries()
    have = hooks_present(settings, plug)
    via = [ev for ev in have if ev not in own]
    text = f"Claude Code hooks in {sp}: {len(have)} of 4"
    if via:
        text += f" ({len(via)} of them from the stackshot plugin)"
    return len(have) == 4, text


SERVER_UNIT = Path.home() / ".config" / "systemd" / "user" / "stackshot.service"          # the server's unit: a user unit, this box is the server box
SYSTEM_UNIT = Path(os.environ.get("STACKSHOT_SYSTEM_UNIT_DIR") or "/etc/systemd/system") / "stackshot.service"   # the removed system scope's; only noted (tests point it elsewhere)
WHOAMI_PY = "from stackshot.fleet import client; import json; st, b = client.get('whoami'); print(json.dumps([st, b, client.server_url()]))"


# What config.py's refusals open with (the import that stops with them prints one per line and nothing else): a line of the [[members]] check (core/members.py `problems`, every line opens `[[members]]`) or the line
# that tells a config still holding the old table's first name (`[[people]] is now [[members]]: ...`). A line that only mentions `[[members]]` somewhere in it is not one of them.
REFUSAL_OPENERS = ("[[members]]", "[[people]] is now [[members]]")


def config_refusals_only(errs: list[str]) -> bool:
    """True when every stderr line of a config that failed to load is one of config.py's own refusals (they are shown whole, one after another); else the last line is shown (a traceback's)."""
    return bool(errs) and all(_is_removed_value_line(e) or e.startswith(REFUSAL_OPENERS) for e in errs)


def _is_removed_value_line(e: str) -> bool:
    """A refusal line of a removed key's value, as config.refused() writes it: `[sec] key = "v" in <file>: removed; "<keep>" is the one value left (...) — set ...`."""
    return e.startswith("[") and ': removed; "' in e and '" is the one value left' in e


def cmd_doctor(a: argparse.Namespace) -> int:
    cfg = default_config()
    missing = 0
    skipped: list[str] = []

    def line(ok: bool, what: str, hint: str = "", warn: bool = False) -> None:
        nonlocal missing
        tag = "ok     " if ok else ("warn   " if warn else "missing")
        if not ok and not warn:
            missing += 1
        say(f"  {tag} {what}" + (f" — {hint}" if hint and not ok else ""))

    def skip(why: str) -> None:            # a check that could not run is a warning, and doctor never ends "all good" over it
        skipped.append(why)
        line(False, f"unit checks skipped: {why}", warn=True)

    def verdict() -> int:
        if missing:
            say(f"{missing} missing" + ("; the unit checks were skipped too" if skipped else ""))
        elif skipped:
            say("nothing missing among the checks that ran, but the unit checks were skipped (see the warning above)")
        else:
            say("all good")
        return 1 if missing or skipped else 0

    # the config through config.py, as the server and the hooks read it; with no config file, what they would fall back to
    env = env_with(cfg) if cfg.is_file() else {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG")}
    r = subprocess.run([sys.executable, "-c", "from stackshot.core import config; import json; print(json.dumps({'file': str(config.PATH), 'cfg': config.CFG, 'obsolete': config.obsolete(), 'notes': config.notes(), 'runner_process': config.runner_process(), 'emails': __import__('stackshot.core.members', fromlist=['x']).emails(), 'autonomy': __import__('stackshot.core.autonomy', fromlist=['x']).problems()}))"],
                       capture_output=True, text=True, env=env, cwd=str(HERE))
    loaded = json.loads(r.stdout) if r.returncode == 0 else {}
    c = loaded.get("cfg") or {}
    secrets = cfg_path(c, "paths", "secrets", default="~/.config/stackshot")
    token = secrets / "client.token"
    # a client machine: no OAuth client and no server unit here, only this machine's half
    client_box = r.returncode == 0 and not (secrets / "oauth.env").exists() and not SERVER_UNIT.is_file()

    if r.returncode != 0:
        say(f"stackshot doctor · mode unknown (the config does not load) · checkout {HERE}")
        errs = r.stderr.strip().splitlines() or ["?"]       # config.py's refusals, one line per removed value, all of them; a traceback: its last line
        line(False, f"config {cfg} loads through config.py", " | ".join(errs) if config_refusals_only(errs) else errs[-1])
        return 1
    if client_box and not cfg.is_file() and not token.is_file():
        say(f"stackshot doctor · nothing installed here yet · checkout {HERE}")
        line(False, f"config {cfg}", "run bin/stackshot setup on the server box, or bin/stackshot client install --url <server> --token-file <file> "
                                     "on another machine")
        return 1
    if client_box:
        return doctor_client(a, cfg, c, env, secrets, line, skip, verdict)

    say(f"stackshot doctor · server box · checkout {HERE}")
    if not cfg.is_file():
        line(False, f"config {cfg}", "run bin/stackshot setup")
        return 1
    line(True, f"config {cfg}")
    if loaded.get("obsolete"):            # keys whose other values are no longer accepted, still in the file at the one value left: harmless, and they can go
        say(f"  note    {', '.join(loaded['obsolete'])} in {cfg}: the other values are no longer accepted and these lines can go (config.py REMOVED)")
    for n in loaded.get("notes") or []:   # a missing setting that turns a rule off without a word (keeper_currency)
        line(False, f"{cfg}: {n}", warn=True)
    if (c.get("frontdoor") or {}).get("backends"):      # the front door's boards, each with the name in its web address (core/board_addresses.py)
        from stackshot.core import board_addresses as _ba
        from stackshot.core import frontdoor_config as _fc
        door = _fc.parse(c)[0]
        try:
            file = _ba.read_strict(door.members_file) if door.members_file else {}
            said = None
        except _ba.AddressError as e:
            file, said = {}, str(e)
        boards, other, declared = _ba.world(door.backends, door.members_file)
        roster = _ba.Roster(boards, other, declared, file)
        from stackshot.registry import connect as _regdb
        held = "registry database" if _regdb.configured() else "addresses file"
        for b in boards:
            src = held if file.get(b) else ("config" if declared.get(b) else "its id")
            say(f"  board   {b}: name {roster.address(b)} ({src})")
        if said:
            line(False, f"board addresses: {said}", warn=True)
        web, inst, beh = c.get("web") or {}, c.get("instance") or {}, c.get("behind_frontdoor") or {}
        for why in _ba.one_name_problems(door.backends, file, path_prefix=str(web.get("path_prefix") or ""), board_url=str(inst.get("board_url") or ""), own=str(beh.get("board_name") or "")):
            line(False, why, warn=True)
    if SYSTEM_UNIT.is_file():             # not this instance's: a unit of a system scope an older install left
        say(f"  note    {SYSTEM_UNIT} exists: the removed system scope's unit, not this instance's (harmless while disabled and stopped; remove its files when the user units have proven themselves)")
    oauth = oauth_values(secrets / "oauth.env")
    filled = sum(oauth.values())
    line(filled == 2, f"oauth.env: {filled} of 2 values set ({secrets / 'oauth.env'})", "put the Google client's id and secret into oauth.env")
    emails = list(loaded.get("emails") or [])
    line(bool(emails) or c.get("auth", {}).get("mode") == "off", f"members' sign-in addresses: {len(emails)} address(es)",
         f"add your Google email to emails of a [[members]] table in {cfg}: nobody can sign in, and the server will not start")
    gaps = list(loaded.get("autonomy") or [])      # the autonomy profile (core/autonomy.py): gaps read as hand-on, so they warn and fix nothing; nothing reads the profile yet
    if gaps:
        for g in gaps:
            line(False, f"autonomy: {g}", warn=True)
    else:
        line(True, "autonomy: every member has a level for every kind")
    line((secrets / "client.token").is_file(), "this box's client token", "run bin/stackshot client install (or setup)")
    port = int(c.get("server", {}).get("port") or 8020)
    base = str(c.get("auth", {}).get("base_url") or "").rstrip("/")
    hub = str(c.get("anchor_hub", {}).get("enabled", False)).lower() in ("true", "1", "yes")
    portal = bool(str(c.get("portal", {}).get("account_id") or "").strip())
    jflag = "--user "
    uu = user_units_installed()
    user = os.environ.get("USER") or getpass.getuser()      # every unit is a user unit, so lingering is always needed
    lg = linger(user)
    whose = f"user units: {', '.join(uu)}" if uu else "the units are user units"
    line(lg == "yes", f"lingering for {user}: {lg} ({whose})",
         f"they stop at logout and do not start at boot until root runs `{LINGER_CMD.format(user=user)}`", warn=lg == "unknown")

    sd, why = systemd_ok(a.no_systemd)
    started = False
    if sd:
        if filled == 2 and emails and unit_active("stackshot.service", True) != "active":
            say("  … stackshot.service is not active: install.sh units --start")
            run([str(HERE / "install.sh"), "units", "--force-host", "--start", "--config", str(cfg)])
            started = True
    else:
        skip(why)

    healthz = f"http://127.0.0.1:{port}/healthz"
    from stackshot.core import local_socket
    sock = local_socket.path_of(c.get("server", {}).get("socket"))
    up = False
    for _ in range(30 if started else 1):
        if http_ok(healthz, 3, socket_path=sock):
            up = True; break
        if started:
            time.sleep(1)
    other = None if sock else someone_else(port)
    if other:                              # what answers there is not this instance's server: another person's on this box, or another program
        line(False, f"port {port} belongs to {other}, not to you", "give this instance a port of its own ([server] port), then ./install.sh units --start")
    else:
        line(up, f"the server answers {f'on its socket {sock}' if sock else healthz}", f"check `journalctl {jflag}-u stackshot.service -n 50`" if sd else "the server is not running")
    if hub and (other := someone_else(int(c.get("anchor_hub", {}).get("hook_port") or 8010))):
        line(False, f"anchor-hub's hook port belongs to {other}, not to you", "give this instance its own [anchor_hub] hook_port")
    meta = base + METADATA_PATH
    line(http_ok(meta, 10, socket_path=local_socket.of(meta, c)), f"OAuth metadata reachable at {meta}", "the HTTPS front does not reach the server yet, or the server is down")

    if sd:
        units = [("stackshot.service", True), ("stackshot-reload.path", True), ("stackshot-puller.service", True)]
        if hub:
            units.append(("anchor-hub.service", True))
        if loaded.get("runner_process", "unit") == "unit" and not read_only_standby():     # config.runner_process() itself, read with the config above: "unit" is the default (not set); "inline", set, is where the server runs the runner and there is no unit to check; a standby has none either (install.sh removes it)
            units.append(("stackshot-minute.service", True))
        for name, user in units:
            st = unit_active(name, user)
            line(st == "active", f"{name}: {st}", "./install.sh units --start" if name != "stackshot-puller.service" else "./install.sh puller --start")
        if portal:
            st = unit_active("stackshot-portal-sync.service", True)           # a oneshot: inactive after a clean run, failed after a bad one
            line(st != "failed", f"stackshot-portal-sync.service: {st}", f"journalctl {jflag}-u stackshot-portal-sync.service")

    repo = cfg_path(c, "paths", "repo")
    if c.get("publish", {}).get("git", True):
        has_origin = "origin" in subprocess.run(["git", "-C", str(repo), "remote"], capture_output=True, text=True).stdout.split()
        line(has_origin, f"data repository {repo}: {'origin remote set' if has_origin else 'no origin remote'}",
             "the publisher commits but cannot push; add a remote or set [publish] git = false", warn=True)
    sp = Path.home() / ".claude" / "settings.json"
    try:
        settings = json.loads(sp.read_text(encoding="utf-8"))
    except Exception:
        settings = {}
    line(*hooks_line(settings, sp), "run bin/stackshot client install")
    if hub:
        line((secrets / "anchor-hub" / "env").is_file(), f"anchor-hub env {secrets / 'anchor-hub' / 'env'}", "create it with the receivers' tokens")
    return verdict()


def doctor_client(a: argparse.Namespace, cfg: Path, c: dict, env: dict, secrets: Path, line, skip, verdict) -> int:
    """doctor on a machine that only runs Claude Code sessions: its token, the server's answer to it, lingering and the puller
    when a puller unit is installed, and the four hooks. Nothing of the server's own (oauth.env, its units, healthz) is checked
    here, and nothing is started."""
    say(f"stackshot doctor · client machine (no oauth.env, no stackshot.service here: checking this machine's client) · checkout {HERE}")
    if cfg.is_file():
        line(True, f"config {cfg}")
    else:
        line(False, f"config: none at {cfg}, so the example's defaults apply (timezone UTC, plain pages)",
             "bin/stackshot client install --url <server> --token-file <file> writes one from the server's settings", warn=True)
    token = secrets / "client.token"
    line(token.is_file(), f"this machine's client token ({token})",
         "on the server box run bin/stackshot client mint <name>, carry the file here, then bin/stackshot client install --url <server> --token-file <file>")
    if token.is_file():
        r = subprocess.run([sys.executable, "-c", WHOAMI_PY], capture_output=True, text=True, env=env, cwd=str(HERE))
        try:
            st, body, url = json.loads(r.stdout)
        except Exception:
            st, body, url = "?", (r.stderr.strip().splitlines() or ["?"])[-1], ""
        machine = ""
        if st == 200:
            try:
                machine = str(json.loads(body).get("machine") or "")
            except Exception:
                pass
        hint = ("the server cannot be reached: is it up, and is the URL right (" + str(secrets / "client.url") + ")?" if st == 0 else
                "the server does not know this token: on the server box run bin/stackshot client mint <name> --rotate, then client install here again"
                if st == 401 else "see the server's journal")
        line(bool(machine), f"the server at {url or '(no URL)'} answers whoami for this machine: " + (machine or f"[{st}] {str(body)[:160]}"), hint)
    uu = user_units_installed()
    if uu:                                                 # a user unit runs without a login session only with lingering
        user = os.environ.get("USER") or getpass.getuser()
        lg = linger(user)
        line(lg == "yes", f"lingering for {user}: {lg} (user units: {', '.join(uu)})",
             f"they stop at logout and do not start at boot until root runs `{LINGER_CMD.format(user=user)}`", warn=lg == "unknown")
    if "stackshot-puller.service" in uu:
        sd, why = systemd_ok(a.no_systemd)
        if sd:
            st = unit_active("stackshot-puller.service", True)
            line(st == "active", f"stackshot-puller.service: {st}", "./install.sh puller --start")
        else:
            skip(why)
    sp = Path.home() / ".claude" / "settings.json"
    try:
        settings = json.loads(sp.read_text(encoding="utf-8"))
    except Exception:
        settings = {}
    line(*hooks_line(settings, sp), "run bin/stackshot client install")
    return verdict()


# ---------------------------------------------------------------------------- client install / mint
def hook_entries(no_puller: bool = False) -> dict[str, list[dict]]:
    """The four page hooks; with no_puller, also client.py's three verbs (register, seen, drain) for a machine whose sessions
    fetch their notices themselves at each prompt instead of through a puller."""
    h = HOOKS_DIR.as_posix()
    cmd = lambda script, *args: " ".join(["bash", shlex.quote(f"{h}/{script}"), *args])
    out = {
        "SessionStart": [{"hooks": [{"type": "command", "command": cmd("session-start.sh"), "timeout": 30}]}],
        "UserPromptSubmit": [{"hooks": [{"type": "command", "command": cmd("project-page.sh", "nag"), "timeout": 30}]}],
        "PostToolUse": [{"matcher": CONNECTOR_TOOLS, "hooks": [{"type": "command", "command": cmd("project-page.sh", "touch"), "timeout": 10}]}],
        "Stop": [{"hooks": [{"type": "command", "command": cmd("project-page.sh", "check"), "timeout": 30}]}],
    }
    if no_puller:
        for ev, verb in (("SessionStart", "register"), ("UserPromptSubmit", "drain"), ("Stop", "seen")):
            out[ev].append({"hooks": [{"type": "command", "command": cmd("client.sh", verb), "timeout": 10}]})
    return out


def merge_hooks(settings: dict, no_puller: bool = False) -> tuple[dict, int]:
    """settings with the hook entries added where their command is not already present → (new settings, entries added)."""
    out = json.loads(json.dumps(settings))
    hooks = out.setdefault("hooks", {})
    added = 0
    for ev, entries in hook_entries(no_puller).items():
        cur = hooks.setdefault(ev, [])
        present = {str(h.get("command") or "") for e in cur if isinstance(e, dict) for h in e.get("hooks") or [] if isinstance(h, dict)}
        for e in entries:
            if all(h["command"] in present for h in e["hooks"]):
                continue
            cur.append(e); added += 1
    return out, added


def toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    return toml_str(str(v))


CLIENT_KEYS = (("instance", ("name", "title", "timezone", "board_url")), ("pages", ("flavor", "dirs")), ("paths", ("brain",)),
               ("subject", ("prefixes",)), ("page_gate", ("keeper_currency",)), ("board_check", ("mode",)), ("gbrain", ("mirror_url",)),
               ("server", ("path",)))


def client_config_text(settings: dict, url: str) -> str:
    """A client box's config: the example, with the instance's non-secret settings (the server's `config` read) and the
    server's URL filled in. A key the server does not send keeps the example's value. The server sends the instance's whole
    [page_gate]; a key retired with the end-of-turn page question (mode, block_after) and still set in an
    instance's config is no CLIENT_KEY, so it is left out."""
    t = EXAMPLE.read_text(encoding="utf-8")
    for sec, keys in CLIENT_KEYS:
        got = dict(settings.get(sec) or {})
        for k in keys:
            if k in got:
                t = patch(t, sec, k, toml_value(got[k]))
    t = patch(t, "client", "url", toml_str(url))
    named = str((settings.get("instance") or {}).get("owner") or "").strip()      # the server's first member, as the wire names it; "" = the board names nobody
    t = write_members(t, named or None, [])
    for b in settings.get("brains") or []:      # the instance's second brains ([[brains]]): their page rules and mirrors, so this box links their pages right
        if isinstance(b, dict) and b.get("name") and b.get("path"):
            t = t.rstrip("\n") + "\n\n[[brains]]\n" + "".join(f"{k} = {toml_value(b[k])}\n" for k in ("name", "path", "mirror_url", "slugs", "prefixes") if k in b) \
                + "remote = true                                      # this box holds no copy and no gbrain home of this brain: the server writes its pages\n"
    t = re.sub(r"\A(# stackshot\.example\.toml)", f"# stackshot.toml — written by `stackshot client install` on {datetime.date.today().isoformat()} "
               f"from the instance's settings at {url} and stackshot.example.toml.\n\\1", t, count=1)
    tomllib.loads(t)                                         # never write a file the code cannot read
    return t


def puller_hint() -> str:
    if os.name == "nt":
        return f"run `pythonw {HERE / 'stackshot' / 'fleet' / 'puller.py'}` as a scheduled task at logon (docs/windows.md)"
    return f"run `python3 {HERE / 'stackshot' / 'fleet' / 'puller.py'}` as a service or scheduled task"


def cmd_client_install(a: argparse.Namespace) -> int:
    if a.print:
        say(json.dumps({"hooks": hook_entries(a.no_puller)}, indent=2))
        return 0
    if bool(a.url) != bool(a.token_file):
        say("--url and --token-file go together"); return 2
    cfg = default_config()
    env = {**os.environ}
    if cfg.is_file():
        env["STACKSHOT_CONFIG"] = str(cfg)
    r = subprocess.run([sys.executable, "-c", "from stackshot.core import config; import json; print(json.dumps([str(config.secrets()), str(config.PATH) != str(config.EXAMPLE)]))"],
                       capture_output=True, text=True, env=env, cwd=str(HERE))
    if r.returncode != 0:
        say("cannot read the config: " + (r.stderr.strip().splitlines() or ["?"])[-1]); return 1
    sec_s, have_config = json.loads(r.stdout)
    secrets = Path(sec_s)
    if a.url:
        src = Path(os.path.expanduser(a.token_file))
        try:
            tok = src.read_text(encoding="utf-8").strip()
        except OSError as e:
            say(f"cannot read the token file: {e}"); return 1
        if not tok or len(tok.split()) != 1:
            say(f"{src} does not hold one token"); return 1
        secrets.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(secrets / "client.token", tok + "\n")
        write_private(secrets / "client.url", a.url.rstrip("/") + "\n")
        say(f"token → {secrets / 'client.token'} (0600, not shown) · server → {a.url.rstrip('/')} ({secrets / 'client.url'})")
        if have_config or os.environ.get("STACKSHOT_CONFIG"):
            say("config: this machine has one; left as it is")
        else:                                                # a fresh client box: the instance's timezone, page flavor and gate
            g = subprocess.run([sys.executable, "-c", "from stackshot.fleet import client; import json, sys; st, b = client.get('config'); print(json.dumps([st, b]))"],
                               capture_output=True, text=True, env=env, cwd=str(HERE))
            try:
                st, body = json.loads(g.stdout)
                settings = json.loads(body) if st == 200 else None
            except Exception:
                st, settings = "?", None
            if isinstance(settings, dict):
                cfg = default_config()
                cfg.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                cfg.write_text(client_config_text(settings, a.url.rstrip("/")), encoding="utf-8")
                env["STACKSHOT_CONFIG"] = str(cfg)
                inst = settings.get("instance") or {}
                say(f"config → {cfg} (the instance's settings: timezone {inst.get('timezone') or '?'}, pages flavor "
                    f"{(settings.get('pages') or {}).get('flavor') or '?'})")
            else:
                say(f"config: could not read the instance's settings from the server [{st}]; this machine uses the example's "
                    "defaults (timezone UTC, plain pages) until client install runs again")
    elif (secrets / "client.token").is_file():
        say(f"token: {secrets / 'client.token'} (from setup or an earlier install)")
    else:
        say(f"no token at {secrets / 'client.token'}: on the server box run bin/stackshot setup; on another machine pass --url and --token-file")
        return 1
    if a.no_puller:
        say("puller: none (--no-puller); the sessions' hooks register them and fetch what waits at each prompt (client.py)")
    elif a.no_systemd or not shutil.which("systemctl"):
        say(f"puller: not installed ({'--no-systemd' if a.no_systemd else 'no systemd on this box'}); {puller_hint()}")
    else:
        rr = run([str(HERE / "install.sh"), "puller", "--start"] + (["--config", str(cfg)] if cfg.is_file() else []), env=env)
        if rr.returncode != 0:
            say("puller: install.sh puller failed (see above)")
    sp = Path.home() / ".claude" / "settings.json"
    try:
        old_text = sp.read_text(encoding="utf-8")
        settings = json.loads(old_text) if old_text.strip() else {}
    except FileNotFoundError:
        old_text, settings = "", {}
    except json.JSONDecodeError as e:
        say(f"{sp} is not valid JSON ({e}); fix it, or add the hooks by hand from bin/stackshot client install --print"); return 1
    new, added = merge_hooks(settings, a.no_puller)
    if not added:
        say(f"hooks: all {'seven' if a.no_puller else 'four'} already in {sp}")
        return 0
    new_text = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
    old_cmp = json.dumps(settings, indent=2, ensure_ascii=False) + "\n" if settings else ""
    sys.stdout.writelines(difflib.unified_diff(old_cmp.splitlines(True), new_text.splitlines(True), str(sp), str(sp) + " (new)"))
    sp.parent.mkdir(parents=True, exist_ok=True)
    if sp.exists():
        bak = sp.with_name(f"settings.json.bak-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(sp, bak)
        say(f"backup → {bak}")
    tmp = sp.with_name(".settings.json.tmp")
    tmp.write_text(new_text, encoding="utf-8")
    os.replace(tmp, sp)
    say(f"hooks: {added} added to {sp}; start a new Claude Code session to load them")
    return 0


MINT_PY = """import json, os, shlex, sys
from stackshot.fleet import client
name, rotate, named, member, operations = sys.argv[1].strip(), sys.argv[2] == "1", sys.argv[3], sys.argv[4], sys.argv[5] == "1"    # named: the STACKSHOT_CONFIG prefix of a printed command
path = os.path.join(client.TOKENS, name + ".token")
had = name in client._clients() or os.path.isfile(path)
if client._clients().get(name, {}).get("jobs_only"):    # this command takes no --jobs-only: name the one that does
    sys.exit(f"{name} has a jobs-only token, which `stackshot client mint` does not re-mint: run `{named}python3 {shlex.quote(client.__file__)} mint {name} --jobs-only` "
             f"(give --member and --operations again, a re-mint keeps neither), or `{named}stackshot client revoke {name}` first")
if had and not rotate:
    print(json.dumps({"refused": path})); sys.exit(0)
entry = client._clients().get(name, {})
whose, marked = entry.get("member", ""), bool(entry.get("operations"))
if whose and not member:    # a new token keeps no member unless it is named
    sys.exit(f"{name}'s token records the member {whose}: run it again with --rotate --member {shlex.quote(whose)}" + (" --operations" if marked else ""))
if marked and not operations:    # nor the operations mark unless it is asked for
    sys.exit(f"{name}'s token has the operations mark: run it again with --rotate --member {shlex.quote(member)} --operations (to drop the mark, `{named}stackshot client revoke {shlex.quote(name)}` first)")
try: print(json.dumps({"path": client.mint(name, member, operations), "rotated": had}))
except ValueError as e: print(e, file=sys.stderr); sys.exit(1)
"""


def cmd_client_mint(a: argparse.Namespace) -> int:
    cfg = default_config()
    env = env_with(cfg) if cfg.is_file() else dict(os.environ)
    named = f"STACKSHOT_CONFIG={shlex.quote(os.path.abspath(cfg))} " if os.environ.get("STACKSHOT_CONFIG") else ""
    if a.member is not None and not a.member.strip():
        print("--member names whose machine it is: give the member's name, or leave the option out", file=sys.stderr)
        return 1
    r = subprocess.run([sys.executable, "-c", MINT_PY, a.name, "1" if a.rotate else "0", named, (a.member or "").strip(), "1" if a.operations else "0"], capture_output=True, text=True, env=env, cwd=str(HERE))
    if r.returncode != 0:
        sys.stderr.write(r.stderr); return 1
    d = json.loads(r.stdout)
    if "refused" in d:
        print(f"{a.name} already has a token ({d['refused']}); minting again would make the copy on that machine stop working. "
              "Rerun with --rotate to replace it.", file=sys.stderr)
        return 2
    say(d["path"])
    if d.get("rotated"):
        print(f"rotated: the old token for {a.name} no longer works, and any copy of the old file is now invalid; carry this file to "
              f"that machine and run client install there again", file=sys.stderr)
    return 0


# ---------------------------------------------------------------------------- autonomy
AUTONOMY_EXIT = {"auto": 0, "when-told": 10, "ask-first": 11, "hand-on": 12}


def cmd_autonomy(a: argparse.Namespace) -> int:
    """Print the level of one kind of action for one person (core/autonomy.py `level`, the one reader) and exit with its code:
    0 auto, 10 when-told, 11 ask-first, 12 hand-on. A config that does not load, an unknown person or kind and a missing file all read hand-on.
    Read only: nothing here writes the profile."""
    try:
        from stackshot.core import autonomy
        word = autonomy.level(a.person, a.kind)
    except (Exception, SystemExit):
        word = "hand-on"
    if word not in AUTONOMY_EXIT:
        word = "hand-on"
    say(word)
    return AUTONOMY_EXIT[word]


# ---------------------------------------------------------------------------- the programs of the package
# `stackshot <program> ...` runs the module as `python3 -m` would, with the arguments after the program's name. No program has a path at the checkout's root.
PROGRAMS = {
    "config": ("stackshot.core.config", "the instance config: get, path, state, secrets, file, check"),
    "client": ("stackshot.fleet.client", "one machine's half of stackshot: get, post, message ... (install and mint are the setup commands above)"),
    "push": ("stackshot.fleet.push", "deliver one notice line into a live session's inbox"),
    "puller": ("stackshot.fleet.puller", "one machine's fetcher"),
    "connectors": ("stackshot.fleet.connectors", "one name for every call to this instance's own connectors"),
    "session-ids": ("stackshot.fleet.session_ids", "the one-shot migration to permanent session ids"),
    "versions": ("stackshot.fleet.versions", "installed vs latest, for the Machines panel"),
    "pages": ("stackshot.projects.pages", "the project-page half of the board"),
    "translate": ("stackshot.service.translate", "translate --backfill (the items already on the board into Korean) or --item ID (one item again), when [translate] is on (needs the server extra)"),
    "keeper-mark": ("stackshot.projects.keeper_mark", "the one-time pass that puts the keeper mark on every live project of the record"),
    "projects": ("stackshot.projects.projects", "the project record"),
    "rename-page": ("stackshot.projects.rename_page", "move gbrain pages to new slugs (server box only)"),
    "anchors": ("stackshot.anchors.anchors", "project anchors"),
    "anchor-hub": ("stackshot.anchors.anchor_hub", "receive change events on a project's anchors and notify the bound sessions"),
    "anchor-hub-google-auth": ("stackshot.anchors.anchor_hub_google_auth", "one-time Google authorization for anchor-hub"),
    "audit": ("stackshot.audit.audit", "the server side of the daily board audit"),
    "audit-run": ("stackshot.audit.audit_run", "the daily board audit as a script"),
    "health": ("stackshot.health.health", "the board health check: `health boards` over every board, `health run` on one (`--dry-run` shows what it would do and does nothing), `health forget GID` (docs/stall-and-ladder/24-the-board-health-session.md)"),
    "held": ("stackshot.waits.held", "notices held for a background agent until its next turn"),
    "router-live": ("stackshot.router.router_live", "the router that rules the notices"),
    "ghmigrate": ("stackshot.github.ghmigrate", "move a board store's open items onto GitHub Issues"),
    "server": ("stackshot.web.server", "the MCP connector and the board (needs the server extra: uv run --extra server stackshot server)"),
    "minute": ("stackshot.web.minute", "the minute set's runner as a process of its own, when [runner] process = \"unit\" (needs the server extra: uv run --extra server stackshot minute)"),
    "requests": ("stackshot.tools.request_summary", "the server's request log: `requests summary` (p50 and p95 per route, the slowest calls, the errors, the starts)"),
    "frontdoor-token": ("stackshot.frontdoor.boardtoken", "copy a board's machine token (its oauth.env; --board NAME for a board made by board-create) into the front door's token file, after a new token (docs/front-door.md)"),
    "page-commit": ("stackshot.web.page_commit", "commit page files a script wrote straight into the brain's tree, as the board's page-written notice does (server box only; needs the server extra; docs/front-door.md, A brain write reaches the board)"),
    "publish": ("stackshot.web.publish", "the stackshot publisher"),
    "standby-copy": ("stackshot.tools.standby_copy", "one consistent copy of the server's data for a standby, and `standby-copy --verify DIR` to check a received one (docs/standby-copy.md)"),
    "standby-push": ("stackshot.tools.standby_push", "push one consistent copy of the server's data to a standby over ssh, on the settings of [standby_copy] (docs/standby-copy.md)"),
    "pages-mirror": ("stackshot.projects.pages_mirror", "keep a git mirror of the pages folder current: copy it into a checkout, commit and push, on the [pages] mirror_* settings (docs/pages-mirror.md)"),
    "memo-files-clean": ("stackshot.tools.memo_files_clean", "the daily pass over the memo-box files: remove them 30 days after the item closed and unsent uploads after 24 hours (docs/memo-files.md)"),
    "render": ("stackshot.web.render", "the board's text renderer"),
    "sample-board": ("stackshot.tools.sample_board", "the item, brief and list pages of an invented board, read-only on 127.0.0.1, for a render check (needs the server extra: uv run --extra server stackshot sample-board)"),
    "render-cookie": ("stackshot.web.auth.render_cookie", "issue, list and revoke the read-only session cookie a headless renderer uses (server box only; needs the server extra; docs/render-cookie.md)"),
}


SERVER_PROGRAMS = ("server", "minute", "anchor-hub", "audit", "audit-run", "health", "router-live")     # what the server box runs: its notices are delivered on this box (push.py), never sent on to a server


def run_program(name: str, args: list[str]) -> int:
    """Run the package's module for `name` as __main__ with sys.argv = [`stackshot <name>`, *args]; the module's own exit code is this one's.
    runpy puts the module's file in sys.argv[0] and, from Python 3.14, argparse names a parser after `python -m <module>`: a parser the module made
    without a prog is given `stackshot <name>`, so `stackshot ghmigrate -h` prints that, the command that was typed."""
    import runpy
    if name in SERVER_PROGRAMS:
        os.environ["ANCHOR_PUSH_MODE"] = "local"      # the push.py these start (and their children) delivers here, whatever [client] push_mode or an inherited mode says: it cannot send through itself
    sys.argv = [f"stackshot {name}", *args]
    _init = argparse.ArgumentParser.__init__

    def init(self, *a, **kw):
        if not a and kw.get("prog") is None:
            kw["prog"] = f"stackshot {name}"
        _init(self, *a, **kw)
    argparse.ArgumentParser.__init__ = init
    try:
        runpy.run_module(PROGRAMS[name][0], run_name="__main__", alter_sys=True)
    except SystemExit as e:
        if e.code is None or isinstance(e.code, int):
            return e.code or 0
        print(e.code, file=sys.stderr)
        return 1
    finally:
        argparse.ArgumentParser.__init__ = _init
    return 0


def main(argv: list[str] | None = None) -> int:
    """The `stackshot` command: the setup commands, or `stackshot <program> ...`."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv == ["--version"]:      # before the subcommand parser, which requires a subcommand
        from stackshot import version as _version
        print(_version.line())
        return 0
    if argv and argv[0] in PROGRAMS and not (argv[0] == "client" and (argv[1:2] in (["install"], ["mint"]) or argv[1:2] in (["-h"], ["--help"]) or not argv[1:])):
        return run_program(argv[0], argv[1:])
    return setup_main(argv)


def setup_main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="stackshot", description="Set up, check and connect a stackshot instance. INSTALL.md walks through it. "
                                                              "Any other program of the package runs as `stackshot <program> ...`.",
                                epilog="programs:\n" + "\n".join(f"  {n:<24}{d}" for n, (_, d) in PROGRAMS.items()), formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="store_true", help="print the release version and the checkout's commit, then exit")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="write the config, the data repository, the secrets and the units",
                       description="Write the instance config (to $STACKSHOT_CONFIG or ~/.config/stackshot/stackshot.toml), the data "
                                   "repository with RULES.md and a first page, the secrets directory with an empty oauth.env, this box's "
                                   "client token, and the systemd units; then print the Google redirect URI and the connector URL.")
    s.add_argument("--owner", help="your name as the board says it (default $USER)")
    s.add_argument("--tz", help="your timezone (default /etc/timezone, timedatectl, else UTC)")
    s.add_argument("--base-url", help="the public base URL (default http://127.0.0.1:<server.port>)")
    s.add_argument("--port", type=int, help="the server's local port, [server] port (default 8020); a second person on the same "
                                            "box sets up under their own account with a port of their own")
    s.add_argument("--emails", help="Google emails allowed to sign in, comma-separated (default none)")
    s.add_argument("--prefixes", help='tags an older title may still open with, hidden wherever a title is shown, comma-separated, e.g. "[work] ,[home] " (default none)')
    s.add_argument("--data", help="the data repository (default ~/stackshot-data)")
    s.add_argument("--pages", help="the project pages directory (default <data>/pages)")
    s.add_argument("--yes", action="store_true", help="ask nothing: the defaults fill the gaps")
    s.add_argument("--force", action="store_true", help="rewrite an existing config")
    s.add_argument("--no-systemd", action="store_true", help="skip the unit step")
    s.set_defaults(fn=cmd_setup)

    d = sub.add_parser("doctor", help="check the instance; start the server once oauth.env is filled",
                       description="Print a checklist (exit 1 when anything is missing or a unit check could not run). With both "
                                   "oauth.env values set and the server not active, run install.sh units --start and wait for /healthz. "
                                   "On a client machine (no oauth.env and no stackshot.service installed) check only this machine's "
                                   "token, the server's whoami for it, lingering and the puller when its unit is installed, and the hooks.")
    d.add_argument("--no-systemd", action="store_true", help="skip the unit checks and the start")
    d.set_defaults(fn=cmd_doctor)

    au = sub.add_parser("autonomy", help="print a person's level for one kind of action (read only); the exit code carries it",
                        description="Print the level of KIND for PERSON from the autonomy profile (paths.autonomy): auto, when-told, ask-first or "
                                    "hand-on. Exit 0 for auto, 10 for when-told, 11 for ask-first, 12 for hand-on, which is also what an "
                                    "unknown person or kind, a missing file and a config that does not load read; 2 for a usage error. "
                                    "Read only: it never writes the profile.")
    au.add_argument("person", help="the member's name or alias")
    au.add_argument("kind", help="the kind of action, e.g. release")
    au.set_defaults(fn=cmd_autonomy)

    b = sub.add_parser("board-create", help="make one more board with its brain database (a plan first; --yes makes it)",
                       description="Print the plan for a board NAME with its data repository, config, process unit text, brain database login, the unit text of its gbrain, "
                                   "a read-and-write-only token for it (written to a 0600 file, never printed), its secrets/oauth.env (a new machine token, and placeholders to replace for the "
                                   "Google client id and secret) and secrets/frontdoor.token (the same machine token), and members (an address that an existing member already holds adds the board to that member, and the plan says so per address; an address nobody holds becomes a new member); "
                                   "with --yes make what the plan marks new. A second run changes nothing. It sends no mail and starts nothing. "
                                   "A made brain embeds with voyage:voyage-4: VOYAGE_API_KEY is copied into its secrets/brain.env from the private env file [board_create] voyage_env_file names; with none named, put the operator's Voyage key there yourself, or nothing is found by meaning. "
                                   "With --brain-url the board uses a brain that already runs and the pieces of a made brain are marked skipped. "
                                   "The database server is read from [board_create.brain_server] of the config, the gbrain program from [board_create] gbrain_program.")
    b.add_argument("name", help="the board's name: 2 to 32 lower-case letters, digits and hyphens, a letter first; `howard` and `howardpark` are kept for the first board")
    b.add_argument("members", nargs="+", metavar="ADDRESS", help="the members' Google addresses; the first is the board's admin (its member name is written to [invites] admins). An address of an existing member adds the board to that member")
    b.add_argument("--port", type=int, required=True, help="the board's local port, [server] port")
    b.add_argument("--brain-port", type=int, help="the local port of the board's own gbrain (default: --port plus one)")
    b.add_argument("--brain-url", metavar="URL", help="attach the board to a brain that already runs, at this http or https address of its MCP endpoint (for example http://127.0.0.1:3002/mcp), instead of making one: no brain database, login, "
                   "process, spend watcher or [brain_db] is made; put a token of that brain in secrets/brain.token yourself. Not together with --brain-port")
    b.add_argument("--kind", choices=("shared", "personal"), default="shared", help="[board] kind of the new board: shared (the default: several members; it never reads a person's own accounts) or personal (one person, one address; the agents that act for them may read their own mailbox, Drive and the like)")
    b.add_argument("--no-agent", action="store_true", help="for --kind personal: the member runs no agent (their own AI app connects through the front door; no machine, puller or session). Writes [board] agents = false, so `board check` asks for no agent machine's pieces, and makes the board's own brain write its pages into the board's pages folder")
    b.add_argument("--base-url", help="the board's public base URL (default http://127.0.0.1:<port>)")
    b.add_argument("--yes", action="store_true", help="make what the plan marks new (without it the command only prints the plan)")
    b.set_defaults(fn=cmd_board_create)

    bp = sub.add_parser("board-personal", help="make a personal board for each member who signed in and has none (a plan first; --yes makes them)",
                        description="List the members of the members file who have signed in and hold no personal board of their own, and for each print board-create's plan for one (kind personal, the member its only member, "
                                    "its name the member's name as a slug, its port the next free one above [board_create] personal_port_base, which must be set). With --yes make what the plans mark new. A second run changes nothing. "
                                    "It sends no mail or message, writes neither the front door's config nor another board's config (the line to add is printed) and starts nothing. "
                                    "[board_create] personal_accounts = registered counts every registered address, even before its first sign-in. Without --brain-url each board gets a brain of its own, as board-create makes it.")
    bp.add_argument("--brain-url", metavar="URL", help="attach the board to a brain that already runs, at this http or https address of its MCP endpoint (as board-create --brain-url); refused when more than one member is due a board, since they would share one brain")
    bp.add_argument("--yes", action="store_true", help="make what the plans mark new (without it the command only prints them)")
    bp.add_argument("--record", action="store_true", help="only record each board in the registry database, hosted nowhere and on no list; board-create makes it later under the same name")
    bp.set_defaults(fn=cmd_board_personal)

    pj = sub.add_parser("personal-boards", help="the fixed job: make each due personal board and its brain with no hand step (off unless [board_create] personal_job = true)",
                        description="Takes no argument. Makes each due personal board as `board-personal --yes` does (with the daily cap of [board_create] personal_spend_cap_usd_per_day, the Google sign-in client of "
                                    "google_env_file and the brain record with personal_backup_destination), then links, enables and starts its units, adds its front door entry to the config and restarts the front "
                                    "door. A board that did not finish is finished by the next run. Refuses, making nothing, while a setting it needs is missing (docs/front-door.md, Creating a board).")
    pj.set_defaults(fn=cmd_personal_boards)

    bn = sub.add_parser("brains", help="the brain records of the registry: list them, or write the missing ones",
                        description="One record for each board's brain in the registry database (migration 0010): hosted or attached, database server, database, login, port, address, daily cap, maintenance, "
                                    "backup destination and owners. No password or token is in it.")
    bns = bn.add_subparsers(dest="bcmd", required=True)
    bl = bns.add_parser("list", help="every record, one line each (--json for a job to read)")
    bl.add_argument("--json", action="store_true", help="print the records as a JSON list")
    bs = bns.add_parser("seed", help="write the record of each board that has none, from the board's config; a dry run by default")
    bs.add_argument("--apply", action="store_true", help="write (without it nothing is written)")
    bs.add_argument("--backup", action="append", default=[], metavar="BOARD=DESTINATION", help="the backup destination of a board, a short name; repeatable; written on a record already there too")
    bn.set_defaults(fn=cmd_brains)

    br = sub.add_parser("board-rename", help="change the name of a board (the one name: its web address, its label, the `board` argument)",
                        description="Set the name of the board BOARD (its id, as in [[frontdoor.backends]] name) to NAME: 2 to 32 lower-case letters, digits and hyphens, a letter first, "
                                    "not reserved (the two names kept for the first board belong to it, `main`) and not the name or id of another board. The web address, the label in the my-boards list, "
                                    "the header and the `board` argument of a call all say the name; the id still works in a call. The name is kept in "
                                    "board-addresses.json beside the members file.")
    br.add_argument("board", help="the board's id")
    br.add_argument("address", metavar="NAME", help="the new name")
    br.set_defaults(fn=cmd_board_rename)

    ba = sub.add_parser("board-addresses", help="list each board's name; --yes names the boards whose id cannot be a name",
                        description="List each board with its name (its id, unless it was given another). A board whose id cannot be a name would get one: the name of its one member as a slug. "
                                    "Without --yes nothing is written. With --yes the proposals are written to board-addresses.json beside the members file, in one rename.")
    ba.add_argument("--yes", action="store_true", help="write the proposed names")
    ba.set_defaults(fn=cmd_board_addresses)

    bk = sub.add_parser("board", help="check a board's wiring (board check)",
                        description="Commands on one board. `check` is the only one so far.")
    bks = bk.add_subparsers(dest="board_cmd", required=True)
    ck = bks.add_parser("check", help="fail, one line per missing piece, for a board that is still the template's (exit 1)",
                        description="Read the board's own config (NAME is a board of [board_create] boards_dir; or the path of its stackshot.toml) and print one FAIL line per piece that is still the "
                                    "template's value or missing (not [anchor_hub] hook_url and enabled for a board the main instance's anchor-hub serves: a folder of the main config's [board_create] boards_dir while its [anchor_hub] is enabled, read from --main-config): [ui] locale_dir, [paths] fleet_names, [audit], [router], [agents_box], [anchor_hub], [canvas] write, the board's minute and "
                                    "anchor-hub units (a file check: installed, and pointing at this config by STACKSHOT_CONFIG; not a check that they run; the audit has no unit of a board's own: the one stackshot-audit.timer audits every board of the registry, so it is not checked here), its machine token and inbox, its pages checkout. With --live it also probes the running board: "
                                    "/client/whoami through the front door with its own token, the sessions its machines' polls hold, the main instance's all-boards read of it and the main instance's "
                                    "brain read of its pages (a FAIL when they are not registered in the main instance's config), and `systemctl --user is-enabled` of its minute unit; without it each is printed "
                                    "`SKIP (needs a live board)`. A probe that cannot run here is a SKIP line, counted as `not run`, never as complete. Exit 0 when nothing is missing (a skipped probe never fails it), "
                                    "1 when anything is missing, 2 when the board is not found. "
                                    "A board whose config says [board] agents = false (board-create --no-agent) is not asked for what only an agent machine supplies (fleet_names, [audit], [anchor_hub] and its unit, machine token, inbox, "
                                    "and with --live the /client/* route, heartbeat and main instance's brain read), and a NOTE line says so. "
                                    "It writes nothing and changes no config (docs/front-door.md, Checking a board).")
    ck.add_argument("board", help="the board's name, or the path of its stackshot.toml")
    ck.add_argument("--live", action="store_true", help="also probe the running board (run it where the board and the front door run)")
    ck.add_argument("--unit-dir", default="~/.config/systemd/user", help="where the units are installed (default ~/.config/systemd/user)")
    ck.add_argument("--main-config", default="", help="the main instance's config, read for its front door, [[brains]] and whether its anchor-hub serves this board (default ~/.config/stackshot/stackshot.toml; the checks never read it from STACKSHOT_CONFIG, but a board given by NAME is looked up in the boards_dir of the config STACKSHOT_CONFIG names, else of that default)")
    ck.set_defaults(fn=cmd_board_check)

    rg = sub.add_parser("registry", help="the registry database: import the members and board addresses files into it",
                        description="import: compare the members file and board-addresses.json with the registry database ([registry_database] of the config) and print one line per member and "
                                    "per board (new, same, differs, only in the database; member keys and counts, never an address). Nothing is written without --write, which loads the database from the "
                                    "files in one transaction and sets registry_state.loaded as its last statement; a second import changes nothing. A loaded database that differs from the files is "
                                    "not overwritten without --replace.")
    rgs = rg.add_subparsers(dest="rcmd", required=True)
    ri = rgs.add_parser("import", help="dry run by default; --write loads the database from the files")
    ri.add_argument("--write", action="store_true", help="load the database (one transaction)")
    ri.add_argument("--replace", action="store_true", help="with --write: overwrite a loaded database that differs from the files")
    ri.add_argument("--members-file", help="the members file (default: [frontdoor] members_file of the config); board-addresses.json is read beside it")
    ri.set_defaults(fn=cmd_registry_import)

    c = sub.add_parser("client", help="this machine's client: install, or mint a token for another machine",
                       description="install: store a token, start the puller, add the hooks · mint NAME: a token for another machine")
    cs = c.add_subparsers(dest="ccmd", required=True)
    ci = cs.add_parser("install", help="store the token, start the puller, add the four hooks",
                       description="With --url and --token-file, store that token and URL under the secrets directory and, on a "
                                   "machine with no config yet (and no STACKSHOT_CONFIG), write ~/.config/stackshot/stackshot.toml with the "
                                   "instance's non-secret settings read from the server; without them, use the token setup made. Then "
                                   "install and start the puller (systemd user unit) and merge the four hooks into ~/.claude/settings.json "
                                   "(backup and diff first; an entry already present is not added twice).")
    ci.add_argument("--url", help="the server's public base URL (with --token-file)")
    ci.add_argument("--token-file", help="the token file minted on the server box (with --url)")
    ci.add_argument("--print", action="store_true", help="print the hooks fragment and write nothing")
    ci.add_argument("--no-systemd", action="store_true", help="do not install the puller unit")
    ci.add_argument("--no-puller", action="store_true", help="no puller on this machine: also wire client.py's register, seen and drain "
                                                             "hooks, so the sessions fetch what waits for them at each prompt")
    ci.set_defaults(fn=cmd_client_install)
    cm = cs.add_parser("mint", help="mint a token for another machine; prints the token file's path",
                       description="On the server box: a new token for NAME (letters, digits, - _ .). The server keeps its hash; the "
                                   "token is written to <secrets>/client-tokens/NAME.token (0600) and never printed. A NAME that already "
                                   "has a token is refused unless --rotate.")
    cm.add_argument("name")
    cm.add_argument("--rotate", action="store_true", help="replace the token NAME already has (the old file stops working)")
    cm.add_argument("--member", help="whose machine it is: a member of the board who is no admin reaches only their own sessions through it "
                                     "(leave out for the instance's own machines)")
    cm.add_argument("--operations", action="store_true", help="with --member: an admin's token is used as the admin's on jobs. A rotate of a token that has the mark takes this again")
    cm.set_defaults(fn=cmd_client_mint)

    a = p.parse_args(argv)
    repair_xdg()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
